import asyncio
import json
import os
import random
import uuid
import websockets

CLIENTS = {}       # ws -> dict(id, room_id)
WAITING_QUEUE = [] # lista di ws in attesa di match
ROOMS = {}         # room_id -> dict(players=[ws_x, ws_o])


def generate_player_id():
    while True:
        pid = f"P-{random.randint(1000, 9999)}"
        if all(info.get("id") != pid for info in CLIENTS.values()):
            return pid


async def send_json(ws, payload):
    try:
        await ws.send(json.dumps(payload))
    except Exception:
        pass


def cleanup_waiting(ws):
    if ws in WAITING_QUEUE:
        WAITING_QUEUE.remove(ws)


async def cleanup_room(ws):
    info = CLIENTS.get(ws)
    if not info:
        return
    room_id = info.get("room_id")
    info["room_id"] = None
    if not room_id or room_id not in ROOMS:
        return

    room = ROOMS.pop(room_id)
    for peer in room["players"]:
        if peer != ws and peer in CLIENTS:
            CLIENTS[peer]["room_id"] = None
            await send_json(peer, {"type": "opponent_left"})


async def try_matchmake():
    # Pulisce eventuali socket chiusi dalla coda
    WAITING_QUEUE[:] = [
        ws for ws in WAITING_QUEUE
        if ws in CLIENTS and getattr(ws, "open", True)
    ]

    while len(WAITING_QUEUE) >= 2:
        ws1 = WAITING_QUEUE.pop(0)
        ws2 = WAITING_QUEUE.pop(0)

        if CLIENTS[ws1].get("room_id") or CLIENTS[ws2].get("room_id"):
            continue

        room_id = f"R-{uuid.uuid4().hex[:8]}"
        ROOMS[room_id] = {"players": [ws1, ws2]}
        CLIENTS[ws1]["room_id"] = room_id
        CLIENTS[ws2]["room_id"] = room_id

        p1_id = CLIENTS[ws1]["id"]
        p2_id = CLIENTS[ws2]["id"]

        await send_json(ws1, {
            "type": "match_found",
            "room_id": room_id,
            "symbol": "X",
            "opponent_id": p2_id,
        })
        await send_json(ws2, {
            "type": "match_found",
            "room_id": room_id,
            "symbol": "O",
            "opponent_id": p1_id,
        })


async def handle_client(ws):
    player_id = generate_player_id()
    CLIENTS[ws] = {"id": player_id, "room_id": None}
    await send_json(ws, {"type": "welcome", "player_id": player_id})

    try:
        async for raw in ws:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = data.get("type")

            if msg_type == "find_match":
                await cleanup_room(ws)
                cleanup_waiting(ws)
                WAITING_QUEUE.append(ws)
                await send_json(ws, {"type": "queued"})
                await try_matchmake()

            elif msg_type == "move":
                idx = data.get("index")
                room_id = CLIENTS[ws].get("room_id")
                if room_id and room_id in ROOMS and isinstance(idx, int) and 0 <= idx <= 8:
                    for peer in ROOMS[room_id]["players"]:
                        if peer != ws:
                            await send_json(peer, {"type": "opponent_move", "index": idx})

            elif msg_type == "rematch":
                room_id = CLIENTS[ws].get("room_id")
                if room_id and room_id in ROOMS:
                    for peer in ROOMS[room_id]["players"]:
                        await send_json(peer, {"type": "rematch_start"})

    finally:
        cleanup_waiting(ws)
        await cleanup_room(ws)
        CLIENTS.pop(ws, None)


async def main():
    port = int(os.environ.get("PORT", "8765"))
    async with websockets.serve(handle_client, "0.0.0.0", port):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
