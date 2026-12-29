"""Compose 专用入口。只服务于绑定在宿主回环地址的单机演示。"""

import os
import sys
from ipaddress import IPv4Address, IPv4Network

import uvicorn

from .app.core import Config
from .app.main import create_app


def demo_config(gateway: str) -> Config:
    address = IPv4Address(gateway)
    if not any(
        address in IPv4Network(subnet)
        for subnet in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("需要指定 Compose 的专用网桥地址。")
    return Config(local_bridge=str(address), demo_auth=True)


def block_outbound(event: str, args: tuple) -> None:
    # 演示进程无需拨出连接。仅是应用内保护，不能代替宿主网络隔离。
    if event in {"socket.connect", "socket.gethostbyname", "socket.sendto"}:
        raise PermissionError("离线演示不访问外部服务。")


if __name__ == "__main__":
    config = demo_config(os.environ["LOCAL_BRIDGE_GATEWAY"])
    sys.addaudithook(block_outbound)
    uvicorn.run(
        create_app(config),
        host="0.0.0.0",
        port=8000,
        proxy_headers=False,
        access_log=False,
        workers=1,
    )
