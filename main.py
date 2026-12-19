import asyncio
import logging
import random
import uuid
import time
from urllib.parse import urlsplit
from websockets.exceptions import WebSocketException
import aiohttp
import os

from ms.base import MSRPCChannel
from ms.rpc import Lobby
import ms.protocol_pb2 as pb

uid = os.getenv("UID", "default_uid")
token = os.getenv("TOKEN", "default_token")

deviceId = f"web|{uid}"

MS_HOST = "https://game.mahjongsoul.com/"
PASSPORT_HOST = "https://passport.mahjongsoul.com/"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


async def main():


    lobby, channel, version_to_force, accessTokenFromPassport = await connect()
    try:
        if not await login(lobby, version_to_force, accessTokenFromPassport):
            raise RuntimeError("Majsoul authentication failed")
    finally:
        await channel.close()


async def gateway_endpoints(session, config):
    player = next((item for item in config["ip"] if item.get("name") == "player"), config["ip"][0])
    routes = sorted(player.get("gateways") or [], key=lambda r: r.get("id") != "route-main")
    endpoints = []
    for route in routes:
        url = route.get("url") or ""
        if url.startswith(("https://", "wss://")):
            endpoints.append(url.replace("https://", "wss://", 1))
    if endpoints:
        return endpoints

    # Older clients use an HTTP discovery service instead of direct sockets.
    regions = player.get("region_urls")
    if not regions:
        raise RuntimeError("No player gateways or region_urls in game config")
    async with session.get(regions[0]["url"] + "?service=ws-gateway&protocol=ws&ssl=true") as res:
        res.raise_for_status()
        servers = (await res.json())["servers"]
    random.shuffle(servers)
    return [f"wss://{server}/gateway" for server in servers]


def varint(value):
    data = bytearray()
    while value >= 128:
        data.append((value & 127) | 128)
        value >>= 7
    data.append(value)
    return bytes(data)


def connection_request(route_id, timestamp):
    # lq.ReqRequestConnection is missing from the bundled protobuf schema.
    route = route_id.encode("utf-8")
    return (b"\x10\x01\x1a" + varint(len(route)) + route
            + b"\x20" + varint(timestamp) + b"\x32\x03Web")


async def resolve_route(session, endpoint, version, fallback):
    host = urlsplit(endpoint).netloc
    try:
        async with session.get(
            f"https://{host}/api/clientgate/routes",
            params={"platform": "Web", "lang": "jp", "version": version},
            timeout=8,
        ) as response:
            response.raise_for_status()
            routes = (await response.json())["data"]["routes"]
            valid = [r for r in routes if isinstance(r.get("id"), str) and r["id"]]
            return next((r["id"] for r in valid if r.get("domain") == host), valid[0]["id"])
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, IndexError, TypeError):
        if not fallback:
            raise
        logging.warning("Route discovery failed, using configured gateway ID")
        return fallback


async def connect():
    async with aiohttp.ClientSession() as session:
        async with session.get("{}version.json".format(MS_HOST)) as res:
            version = await res.json()
            logging.info(f"Version: {version}")
            version = version["version"]
            version_to_force = version.replace(".w", "")

        async with session.get("{}v{}/config.json".format(MS_HOST, version)) as res:
            config = await res.json()
            passport_url = config["yo_service_url"][0]

        endpoints = await gateway_endpoints(session, config)
        route_ids = {r["url"].replace("https://", "wss://", 1): r.get("id")
                     for item in config["ip"] for r in item.get("gateways", []) if r.get("url")}
        async with session.post(
            passport_url + "/user/login/",
            data={
                "uid": uid,
                "token": token,
                "deviceId": deviceId,
            },
        ) as res:
            passport = await res.json()
            accessTokenFromPassport = passport.get("accessToken")
            if not accessTokenFromPassport:
                raise RuntimeError(f"Passport returned no accessToken (HTTP {res.status})")

    for endpoint in endpoints:
        channel = MSRPCChannel(endpoint)
        try:
            await channel.connect(MS_HOST.rstrip("/"))
        except (OSError, asyncio.TimeoutError, WebSocketException) as exc:
            logging.warning("Gateway %s failed: %s", endpoint, type(exc).__name__)
            continue
        logging.info("Connected to %s", endpoint)
        try:
            if endpoint in route_ids:
                async with aiohttp.ClientSession() as discovery:
                    route = await resolve_route(discovery, endpoint, version_to_force, route_ids[endpoint])
                payload = connection_request(route, int(time.time()))
                reply = await asyncio.wait_for(
                    channel.send_request(".lq.Route.requestConnection", payload), timeout=12)
                if reply and reply[0] == 10:
                    raise RuntimeError("Route.requestConnection rejected by gateway")
                logging.info("Route.requestConnection replied for %s", route)
        except Exception:
            await channel.close()
            raise
        return Lobby(channel), channel, version_to_force, accessTokenFromPassport
    raise RuntimeError("No reachable Majsoul gateway")


async def login(lobby, version_to_force, accessTokenFromPassport):
    client_version = f"WebGL_2022-{version_to_force}"
    logging.info("Starting OAuth with %s", client_version)
    reqFromSoulLess = pb.ReqOauth2Auth()
    reqFromSoulLess.type = 7
    reqFromSoulLess.code = accessTokenFromPassport
    reqFromSoulLess.uid = uid
    reqFromSoulLess.client_version_string = client_version

    res = await lobby.oauth2_auth(reqFromSoulLess)

    token = res.access_token
    if not token:
        logging.error("Login Error:")
        logging.error("OAuth error code: %s", res.error.code)
        return False

    # reqOauth2Check = pb.ReqOauth2Check()
    # reqOauth2Check.type = 7
    # reqOauth2Check.access_token = token
    # resOauth2Check = await lobby.oauth2_check(reqOauth2Check)
    # print(resOauth2Check)
    # if not resOauth2Check.has_account:
    #     print("Invalid access token")
    #     return False

    reqOauth2Login = pb.ReqOauth2Login()
    reqOauth2Login.type = 7
    reqOauth2Login.access_token = token

    reqOauth2Login.reconnect = False
    reqOauth2Login.device.is_browser = True
    uuid_key = str(uuid.uuid1())
    reqOauth2Login.random_key = uuid_key
    reqOauth2Login.client_version_string = client_version
    reqOauth2Login.client_version.resource = version_to_force
    reqOauth2Login.gen_access_token = False
    reqOauth2Login.currency_platforms.append(2)

    resOauth2Login = await lobby.oauth2_login(reqOauth2Login)

    if resOauth2Login.error.code:
        raise RuntimeError(f"Login failed (code {resOauth2Login.error.code})")

    logging.info("Game login succeeded")
    reqPayMonthTicket = pb.ReqCommon()
    resPayMonthTicket = await lobby.pay_month_ticket(reqPayMonthTicket)

    print(resPayMonthTicket)

    reqFetchMonthTicketInfo = pb.ReqCommon()
    resFetchMonthTicketInfo = await lobby.fetch_month_ticket_info(reqFetchMonthTicketInfo)

    print(resFetchMonthTicketInfo)

    return True

if __name__ == "__main__":
    asyncio.run(main())
