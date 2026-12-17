import asyncio
import json
import os
import random
import websockets


class MatchmakingServer:
    def __init__(self):
        self.clients = {}       # ws -> {"id": str, "room_id": str | None}
        self.queue = []         # lista di ws in attesa di incontro
        self.rooms = {}         # room_id -> {"players": [ws_x, ws_o], "board": list}
        self.used_ids = set()

    def generate_unique_id(self):
        while True:
            pid = f"P-{random.randint(1000, 9999)}"
            if pid not in self.used_ids:
                self.used_ids.add(pid)
                return pid

    async def send_json(self, ws, payload):
        try:
            await ws.send(json.dumps(payload))
        except Exception:
            pass

    async def try_matchmake(self):
        # Rimuove eventuali connessioni chiuse dalla coda
        self.queue = [ws for ws in self.queue if not ws.closed]

        while len(self.queue) >= 2:
            ws_x = self.queue.pop(0)
            ws_o = self.queue.pop(0)

            if ws_x.closed:
                if not ws_o.closed:
                    self.queue.insert(0, ws_o)
                continue
            if ws_o.closed:
                self.queue.insert(0, ws_x)
                continue

            room_id = f"R-{random.randint(10000, 99999)}"
            self.rooms[room_id] = {
                "players": [ws_x, ws_o],
                "board": [" "] * 9
            }
            self.clients[ws_x]["room_id"] = room_id
            self.clients[ws_o]["room_id"] = room_id

            id_x = self.clients[ws_x]["id"]
            id_o = self.clients[ws_o]["id"]

            await self.send_json(ws_x, {
                "type": "match_found",
                "room_id": room_id,
                "symbol": "X",
                "opponent_id": id_o
            })
            await self.send_json(ws_o, {
                "type": "match_found",
                "room_id": room_id,
                "symbol": "O",
                "opponent_id": id_x
            })

    async def cleanup_client(self, ws):
        info = self.clients.pop(ws, None)
        if not info:
            return

        self.used_ids.discard(info["id"])
        if ws in self.queue:
            self.queue.remove(ws)

        room_id = info.get("room_id")
        if room_id and room_id in self.rooms:
            room = self.rooms.pop(room_id)
            for other_ws in room["players"]:
                if other_ws is not ws and other_ws in self.clients:
                    self.clients[other_ws]["room_id"] = None
                    await self.send_json(other_ws, {"type": "opponent_left"})

    async def handle_message(self, ws, raw_msg):
        try:
            data = json.loads(raw_msg)
        except json.JSONDecodeError:
            return

        msg_type = data.get("type")
        info = self.clients.get(ws)
        if not info:
            return

        if msg_type == "find_match":
            if info["room_id"] is None and ws not in self.queue:
                self.queue.append(ws)
                await self.send_json(ws, {"type": "queued"})
                await self.try_matchmake()

        elif msg_type == "cancel_match":
            if ws in self.queue:
                self.queue.remove(ws)
                await self.send_json(ws, {"type": "match_cancelled"})

        elif msg_type == "move":
            idx = data.get("index")
            room_id = info.get("room_id")
            if not isinstance(idx, int) or idx < 0 or idx > 8 or not room_id:
                return

            room = self.rooms.get(room_id)
            if not room or ws not in room["players"]:
                return

            for other_ws in room["players"]:
                if other_ws is not ws:
                    await self.send_json(other_ws, {
                        "type": "opponent_move",
                        "index": idx
                    })

        elif msg_type == "rematch":
            room_id = info.get("room_id")
            room = self.rooms.get(room_id)
            if not room:
                return
            room["board"] = [" "] * 9
            for p_ws in room["players"]:
                await self.send_json(p_ws, {
                    "type": "rematch_start",
                    "starter": "X"
                })

    async def handler(self, ws):
        player_id = self.generate_unique_id()
        self.clients[ws] = {"id": player_id, "room_id": None}
        await self.send_json(ws, {"type": "welcome", "player_id": player_id})

        try:
            async for message in ws:
                await self.handle_message(ws, message)
        finally:
            await self.cleanup_client(ws)


async def main():
    server = MatchmakingServer()
    host = "0.0.0.0"
    port = int(os.environ.get("PORT", 8765))
    async with websockets.serve(server.handler, host, port):
        await asyncio.Future()  # resta in ascolto ininterrottamente


if __name__ == "__main__":
    asyncio.run(main())
