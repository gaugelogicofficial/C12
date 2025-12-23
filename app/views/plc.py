
import asyncio
import json
from channels.generic.websocket import AsyncWebsocketConsumer
from pymodbus.client import ModbusSerialClient


# ✅ Global shared client instance
global_client = None


class PLCConsumer(AsyncWebsocketConsumer):
    read_addresses = [4105, 4106, 4107]  # You can expand as needed
    write_queue = asyncio.Queue()
    
    async def connect(self):
        await self.accept()
        print("✅ WebSocket connection established.")

        self.reading_task = None
        self.writing_task = None

    async def disconnect(self, close_code):
        global global_client

        if self.reading_task:
            self.reading_task.cancel()
        if self.writing_task:
            self.writing_task.cancel()

        if global_client:
            try:
                global_client.close()
                print("🔌 PLC Disconnected.")
            except Exception as e:
                print(f"⚠️ Error closing PLC client: {e}")
            global_client = None

    async def receive(self, text_data):
        global global_client

        data = json.loads(text_data)

        # ===== START PLC CONNECTION =====
        if data.get("command") == "start_PLC":
            com_port = data.get("com_port")
            baud_rate = int(data.get("baud_rate"))
            bytesize = int(data.get("databit"))
            stopbits = float(data.get("stopbit"))
            parity = data.get("parity").upper()

            if not com_port:
                await self.send(json.dumps({"status": "error", "message": "Invalid PLC parameters."}))
                return

            # ✅ Only connect if no existing valid client
            if not global_client or not global_client.connected:
                await self.connect_to_plc(com_port, baud_rate, bytesize, stopbits, parity)
            else:
                print("✅ PLC already connected.")
                await self.send(json.dumps({"status": "success", "message": "PLC already connected."}))

        # ===== WRITE TO PLC =====
        elif data.get("action") == "write":
            address = data["address"]
            value = data["value"]
            await self.write_queue.put((address, value))

        # ===== READ SINGLE ADDRESS =====
        elif data.get("action") == "read":
            address = data["address"]
            read_data = await self.read_from_plc(address)
            if read_data is not None:
                await self.send(json.dumps({"status": "success", "address": address, "value": read_data}))

    async def connect_to_plc(self, com_port, baud_rate, bytesize, stopbits, parity):
        """Connect once to the PLC and reuse."""
        global global_client

        print(f"🔄 Connecting to PLC on {com_port} at {baud_rate} baud...")

        try:
            global_client = ModbusSerialClient(
                port=com_port,
                baudrate=baud_rate,
                stopbits=stopbits,
                bytesize=bytesize,
                parity=parity,
                timeout=1
            )

            if global_client.connect():
                print("✅ PLC connected successfully!")
                await self.send(json.dumps({"status": "success", "message": "PLC connected successfully."}))

                # Start background read/write loops
                self.reading_task = asyncio.create_task(self.read_loop())
                self.writing_task = asyncio.create_task(self.process_write_queue())
            else:
                print("❌ Failed to connect to PLC.")
                await self.send(json.dumps({"status": "error", "message": "Failed to connect to PLC."}))

        except Exception as e:
            print(f"❌ PLC connection error: {e}")
            await self.send(json.dumps({"status": "error", "message": str(e)}))

    async def process_write_queue(self):
        """Write handler — runs continuously, uses global client."""
        global global_client

        while True:
            address, value = await self.write_queue.get()
            if not global_client or not global_client.connected:
                print("⚠️ Skipping write — PLC not connected.")
                await asyncio.sleep(1)
                continue

            try:
                # print(f"📝 Writing - Address: {address}, Value: {value}")
                result = global_client.write_register(address, value)
                if result.isError():
                    print(f"⚠️ Write failed at address {address}")
                else:
                    pass
                    # print(f"✅ Write successful at address {address}")
            except Exception as e:
                print(f"❌ Error writing to PLC: {e}")

    async def read_from_plc(self, address):
        """Read a single register from global client."""
        global global_client

        if not global_client or not global_client.connected:
            print("⚠️ Cannot read — PLC not connected.")
            return None

        try:
            result = global_client.read_holding_registers(address, count=1)
            if result.isError():
                print(f"⚠️ Read failed at address {address}")
                return None
            return result.registers[0]
        except Exception as e:
            print(f"❌ Error reading PLC address {address}: {e}")
            return None

    async def read_loop(self):
        """Continuously reads all addresses using global client."""
        global global_client

        while True:
            if not global_client or not global_client.connected:
                print("❌ PLC not connected for reading. Retrying...")
                await asyncio.sleep(2)
                continue

            for address in self.read_addresses:
                try:
                    result = global_client.read_holding_registers(address, count=1)
                    if result.isError():
                        print(f"⚠️ Address {address} not ready. Skipping...")
                        continue

                    value = result.registers[0]
                    await self.send(json.dumps({
                        "status": "success",
                        "address": address,
                        "value": value
                    }))
                except Exception as e:
                    print(f"❌ Error reading address {address}: {e}")

                await asyncio.sleep(0.5)  # small delay between reads