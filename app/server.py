import asyncio
import json
from websockets.asyncio.server import serve

HOST = "127.0.0.1"
PORT = 8765

state = {
    "type": "state",
    "state": "loading",
    "offsetX": 0,
    "balance": 1000
}


async def handle_client(websocket):
    print("Browser connected.")

    # The first server message creates the gray loading state.
    await websocket.send(json.dumps(state))

    try:
        async for message in websocket:
            try:
                data = json.loads(message)
                print("Received from browser:", data)

                if data.get("type") == "activate":
                    state["state"] = "active"
                    await websocket.send(json.dumps(state))
                    print("Sent active state.")

                elif data.get("type") == "interaction":
                    action = data.get("action")

                    if action == "drag":
                        state["offsetX"] = min(
                            100,
                            max(-100, state["offsetX"] + data.get("deltaX", 0))
                        )

                    elif action == "click":
                        state["balance"] -= 10

                    state["state"] = "active"
                    await websocket.send(json.dumps(state))

            except (json.JSONDecodeError, TypeError) as error:
                print("Invalid message:", error)

    except Exception as error:
        print("Connection ended:", error)

    finally:
        print("Browser disconnected.")


async def main():
    print(f"Starting WebSocket server at ws://{HOST}:{PORT}")

    async with serve(handle_client, HOST, PORT):
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nWebSocket server stopped.")
