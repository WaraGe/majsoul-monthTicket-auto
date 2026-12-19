import asyncio
import logging
import uuid
import time
import re
from websockets.exceptions import WebSocketException
import aiohttp
import os

from ms.base import MSRPCChannel
from ms.rpc import Lobby
import ms.protocol_pb2 as pb

uid = os.environ["UID"].strip()
login_token = os.environ["TOKEN"].strip()
JP_OAUTH = 21
MS_HOST = "https://game.mahjongsoul.com/"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


async def main():


    lobby, channel, product_version = await connect()
    try:
        if not await asyncio.wait_for(login(lobby, product_version), 60):
            raise RuntimeError("Majsoul authentication failed")
    finally:
        await channel.close()


async def get_json(session, url, **kwargs):
    async with session.get(url, timeout=15, **kwargs) as response:
        response.raise_for_status()
        return await response.json(content_type=None)


async def discover(session):
    version = (await get_json(session, MS_HOST + "version.json"))["version"]
    async with session.get(MS_HOST + "index.html") as page:
        page.raise_for_status()
        match = re.search(r"""productVersion\s*:\s*["']([^"']+)["']""", await page.text())
        if not match:
            raise RuntimeError("Missing Unity productVersion")
        product = match.group(1)
    config = await get_json(session, MS_HOST + "v" + version + "/config.json")
    player = next(item for item in config["ip"] if item.get("name") == "player")
    for gateway in player["gateways"]:
        try:
            result = await get_json(session, gateway["url"].rstrip("/") + "/api/clientgate/routes",
                                    params={"platform": "Web", "lang": "jp", "version": product})
            routes = []
            for item in result["data"]["routes"]:
                domain = item.get("domain", "")
                if item.get("id") and re.fullmatch(r"[a-z0-9.-]+\.mahjongsoul\.com(?::443)?", domain):
                    routes.append((item["id"], f"wss://{domain}/gateway"))
            if routes:
                return product, routes
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError):
            logging.warning("Route discovery failed for %s", gateway.get("id"))
    raise RuntimeError("No JP routes available")


def route_messages():
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    # Field numbers from JP liqi.json. Web adds platform (field 6).
    schema = descriptor_pb2.FileDescriptorProto(name="jp_route.proto", syntax="proto2")
    for name, fields in [
        ("Connection", [("type", 2, 13), ("route_id", 3, 9), ("timestamp", 4, 4), ("platform", 6, 9)]),
        ("Heartbeat", [("delay", 1, 13), ("no_operation_counter", 2, 13),
                       ("platform", 3, 13), ("network_quality", 4, 13)])
    ]:
        msg = schema.message_type.add(name=name)
        for key, number, kind in fields:
            msg.field.add(name=key, number=number, type=kind, label=1)
    types = descriptor_pool.DescriptorPool().Add(schema).message_types_by_name
    return [message_factory.GetMessageClass(types[k]) for k in ("Connection", "Heartbeat")]


async def connect():
    async with aiohttp.ClientSession() as session:
        product, routes = await discover(session)
    Connection, Heartbeat = route_messages()
    for route, endpoint in routes:
        channel = MSRPCChannel(endpoint)
        connected = False
        try:
            await channel.connect(MS_HOST.rstrip("/"))
            connected = True
            for method, msg in [
                ("requestConnection", Connection(type=1, route_id=route, timestamp=int(time.time()*1000), platform="Web")),
                ("heartbeat", Heartbeat(delay=0, no_operation_counter=0, platform=11, network_quality=0))
            ]:
                reply = await asyncio.wait_for(channel.send_request(".lq.Route." + method, msg.SerializeToString()), 12)
                # Both route replies use field 1 for lq.Error.
                code = pb.ResCommon.FromString(reply).error.code
                if code:
                    raise RuntimeError(f"{method} error {code}")
            logging.info("Route %s ready at %s", route, endpoint)
            return Lobby(channel), channel, product
        except (OSError, asyncio.TimeoutError, WebSocketException, RuntimeError) as exc:
            if connected:
                await channel.close()
            logging.warning("Route %s unavailable: %s", route, exc)
    raise RuntimeError("No reachable Majsoul gateway")


async def login(lobby, product_version):
    client_version = f"WebGL_2022-{product_version}"
    logging.info("Starting OAuth with %s", client_version)
    reqFromSoulLess = pb.ReqOauth2Auth()
    reqFromSoulLess.type = JP_OAUTH
    reqFromSoulLess.code = login_token
    reqFromSoulLess.uid = uid
    reqFromSoulLess.client_version_string = client_version

    res = await lobby.oauth2_auth(reqFromSoulLess)

    token = res.access_token
    if not token:
        logging.error("Login Error:")
        logging.error("OAuth error code: %s", res.error.code)
        return False

    check = await lobby.oauth2_check(pb.ReqOauth2Check(type=JP_OAUTH, access_token=token))
    if not check.has_account:
        raise RuntimeError(f"OAuth account check failed (code {check.error.code})")

    reqOauth2Login = pb.ReqOauth2Login()
    reqOauth2Login.type = JP_OAUTH
    reqOauth2Login.access_token = token

    reqOauth2Login.reconnect = False
    reqOauth2Login.device.CopyFrom(pb.ClientDeviceInfo(
        platform="pc", hardware="pc", os="Windows", is_browser=True,
        software="Chrome", sale_platform="web"))
    uuid_key = str(uuid.uuid4())
    reqOauth2Login.random_key = uuid_key
    reqOauth2Login.client_version_string = client_version
    reqOauth2Login.client_version.resource = product_version
    reqOauth2Login.gen_access_token = False
    reqOauth2Login.client_version.package = product_version
    reqOauth2Login.tag = "jp"
    reqOauth2Login.currency_platforms.extend([1, 3, 5, 9, 12])

    resOauth2Login = await lobby.oauth2_login(reqOauth2Login)

    if resOauth2Login.error.code:
        raise RuntimeError(f"Login failed (code {resOauth2Login.error.code})")

    logging.info("Game login succeeded")
    reqPayMonthTicket = pb.ReqCommon()
    resPayMonthTicket = await lobby.pay_month_ticket(reqPayMonthTicket)

    logging.info("Monthly ticket response code: %s", resPayMonthTicket.error.code)

    reqFetchMonthTicketInfo = pb.ReqCommon()
    resFetchMonthTicketInfo = await lobby.fetch_month_ticket_info(reqFetchMonthTicketInfo)

    logging.info("Monthly ticket information received")

    return True

if __name__ == "__main__":
    asyncio.run(main())
