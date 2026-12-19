import asyncio
import logging
import random
import uuid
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
        return Lobby(channel), channel, version_to_force, accessTokenFromPassport
    raise RuntimeError("No reachable Majsoul gateway")


async def login(lobby, version_to_force, accessTokenFromPassport):
    logging.info("Login with username and password")

    heartBeat = pb.ReqHeatBeat()
    heartBeat.no_operation_counter = 1
    hbRes = await lobby.heatbeat(heartBeat)  # heartbeat는 로그인하기 전에 임의적으로 몇번 통신함

    reqFromSoulLess = pb.ReqOauth2Auth()
    reqFromSoulLess.type = 7
    reqFromSoulLess.code = accessTokenFromPassport
    reqFromSoulLess.uid = uid
    reqFromSoulLess.client_version_string = f"web-{version_to_force}"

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
    reqOauth2Login.client_version_string = f"web-{version_to_force}"
    reqOauth2Login.gen_access_token = False
    reqOauth2Login.currency_platforms.append(2)

    resOauth2Login = await lobby.oauth2_login(reqOauth2Login)

    if resOauth2Login.error.code:
        raise RuntimeError(f"Login failed (code {resOauth2Login.error.code})")

    reqPayMonthTicket = pb.ReqCommon()
    resPayMonthTicket = await lobby.pay_month_ticket(reqPayMonthTicket)

    print(resPayMonthTicket)

    reqFetchMonthTicketInfo = pb.ReqCommon()
    resFetchMonthTicketInfo = await lobby.fetch_month_ticket_info(reqFetchMonthTicketInfo)

    print(resFetchMonthTicketInfo)

    return True

if __name__ == "__main__":
    asyncio.run(main())
