import socket

from scripts.dev_tools import port_free, supported_node


def test_node_engine_ranges():
    for version in ("v20.19.0", "v22.12.0", "v26.7.0"):
        assert supported_node(version)
    for version in ("v18.20.0", "v20.18.9", "v21.9.0", "v22.11.9", "unknown"):
        assert not supported_node(version)


def test_occupied_loopback_port_is_detected():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        assert not port_free(listener.getsockname()[1])
