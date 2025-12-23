import asyncio
import serial
import json
import threading
import time
from asgiref.sync import async_to_sync
from channels.generic.websocket import AsyncWebsocketConsumer
import sys

class SerialConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.group_name = 'serial_group'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        self.serial_connections = {}  # Store COM port connections
        self.serial_threads = {}      # Store threads per COM port
        self.previous_data = {}       # Store last message per COM port
        self.printed_lines = {}       # Track printed COM ports
        self.card_names = {}          # Store card name per COM port
        self.serial_lock = threading.Lock()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data):
        data = json.loads(text_data)
        command = data.get('command')

        if command in ['start_serial', 'start_communication']:
            await self.start_serial_communication(data)

    async def start_serial_communication(self, data):
        com_port = data.get('com_port')
        baud_rate = data.get('baud_rate')
        parity = data.get('parity')
        stopbits = data.get('stopbit')
        bytesize = data.get('databit')
        card = data.get("card")

        self.card_names[com_port] = card  # Store card name for COM port

        if com_port in self.serial_connections:
            print(f"{com_port} is already running.")
            return

        if await self.configure_serial_port(com_port, baud_rate, parity, stopbits, bytesize):
            command_message = "MMMMMMMMMM"  # Example command to send
            self.serial_connections[com_port].write(command_message.encode('ASCII'))

            serial_thread = threading.Thread(
                target=self.serial_read_thread,
                args=(com_port,),
                daemon=True
            )
            self.serial_threads[com_port] = serial_thread
            serial_thread.start()

    async def configure_serial_port(self, com_port, baud_rate, parity, stopbits, bytesize):
        try:
            if not all([com_port, baud_rate, parity, stopbits, bytesize]):
                print("Missing parameters.")
                return False

            ser = serial.Serial(
                port=com_port,
                baudrate=int(baud_rate),
                bytesize=int(bytesize),
                timeout=None,
                stopbits=float(stopbits),
                parity=parity[0].upper()
            )
            self.serial_connections[com_port] = ser
            print(f"✅ Connected to {com_port}.")
            return True
        except (ValueError, serial.SerialException) as e:
            print(f"❌ Error opening {com_port}: {e}")
            return False

    def serial_read_thread(self, com_port):
        try:
            with self.serial_lock:
                ser = self.serial_connections.get(com_port)

            if ser is None:
                print(f"⚠️ Serial port {com_port} not found. Exiting thread.")
                return

            accumulated_data = ""

            while True:
                with self.serial_lock:
                    ser = self.serial_connections.get(com_port)

                if ser is None or not ser.is_open:
                    print(f"⚠️ Serial port {com_port} closed. Exiting thread.")
                    break

                if ser.in_waiting > 0:
                    received_data = ser.read(ser.in_waiting).decode('ASCII', errors='ignore')
                    accumulated_data += received_data

                    if '\r' in accumulated_data:
                        messages = accumulated_data.split('\r')
                        accumulated_data = messages.pop()

                        for message in messages:
                            message = message.strip()
                            if message and self.previous_data.get(com_port) != message:
                                self.previous_data[com_port] = message
                                length = len(message)

                                card_name = self.card_names.get(com_port, "UNKNOWN")
                                # print(f"{com_port} [{card_name}]: {message} (Length: {length})")

                                async_to_sync(self.channel_layer.group_send)(self.group_name, {
                                    'type': 'serial_message',
                                    'message': message,
                                    'com_port': com_port,
                                    'length': length,
                                    'card': card_name,
                                })

                time.sleep(0.1)
        except serial.SerialException as e:
            print(f"❌ Serial exception for {com_port}: {e}")
        except Exception as e:
            print(f"❌ Error in serial read thread for {com_port}: {str(e)}")
        finally:
            with self.serial_lock:
                ser = self.serial_connections.pop(com_port, None)
                self.serial_threads.pop(com_port, None)
            if ser and ser.is_open:
                ser.close()


    def print_com_port_data(self, com_port, message, length, card_name):
        """
        Print data for a COM port with card name and message length.
        """
        if com_port not in self.printed_lines:
            # print(f"{com_port} [{card_name}]: {message} (Length: {length})")
            self.printed_lines[com_port] = True
        else:
            # print(f"{com_port} [{card_name}]: {message} (Length: {length})")
            pass

        sys.stdout.flush()

    async def serial_message(self, event):
        await self.send(text_data=json.dumps({
            'com_port': event['com_port'],
            'message': event['message'],
            'length': event['length'],
            'card': event.get('card', 'UNKNOWN_CARD')
        }))

# communicate with plc using RS48




import asyncio
import json
from channels.generic.websocket import AsyncWebsocketConsumer
from pymodbus.client import ModbusSerialClient

global_client = None


class PLCConsumer(AsyncWebsocketConsumer):
    read_addresses = [4105, 4106, 4107]
    write_queue = asyncio.Queue()

    async def connect(self):
        await self.accept()
        print("✅ WebSocket connected (PLC).")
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
                await asyncio.to_thread(global_client.close)
                print("🔌 PLC disconnected.")
            except Exception as e:
                print(f"⚠️ Error closing PLC: {e}")
            global_client = None

    async def receive(self, text_data):
        global global_client
        data = json.loads(text_data)

        if data.get("command") == "start_PLC":
            com_port = data.get("com_port")
            baud_rate = int(data.get("baud_rate"))
            bytesize = int(data.get("databit"))
            stopbits = float(data.get("stopbit"))
            parity = data.get("parity").upper()

            if not global_client or not global_client.connected:
                await self.connect_to_plc(com_port, baud_rate, bytesize, stopbits, parity)
            else:
                await self.send(json.dumps({"status": "success", "message": "PLC already connected"}))

        elif data.get("action") == "write":
            await self.write_queue.put((data["address"], data["value"]))

        elif data.get("action") == "read":
            address = data["address"]
            value = await self.read_from_plc(address)
            if value is not None:
                await self.send(json.dumps({"status": "success", "address": address, "value": value}))

    async def connect_to_plc(self, com_port, baud_rate, bytesize, stopbits, parity):
        global global_client
        print(f"🔄 Connecting to PLC on {com_port} ...")
        try:
            global_client = ModbusSerialClient(
                port=com_port, baudrate=baud_rate,
                stopbits=stopbits, bytesize=bytesize,
                parity=parity, timeout=1
            )
            success = await asyncio.to_thread(global_client.connect)
            if success:
                print("✅ PLC connected successfully!")
                await self.send(json.dumps({"status": "success", "message": "PLC connected"}))
                self.reading_task = asyncio.create_task(self.read_loop())
                self.writing_task = asyncio.create_task(self.process_write_queue())
            else:
                await self.send(json.dumps({"status": "error", "message": "PLC connection failed"}))
        except Exception as e:
            print(f"❌ PLC connection error: {e}")
            await self.send(json.dumps({"status": "error", "message": str(e)}))

    async def process_write_queue(self):
        global global_client
        while True:
            address, value = await self.write_queue.get()
            if not global_client or not global_client.connected:
                await asyncio.sleep(1)
                continue
            try:
                await asyncio.to_thread(global_client.write_register, address, value)
            except Exception as e:
                print(f"❌ PLC write error: {e}")

    async def read_from_plc(self, address):
        global global_client
        if not global_client or not global_client.connected:
            return None
        try:
            result = await asyncio.to_thread(global_client.read_holding_registers, address, 1)
            if result.isError():
                return None
            return result.registers[0]
        except Exception as e:
            print(f"❌ Read error: {e}")
            return None

    async def read_loop(self):
        global global_client
        while True:
            if not global_client or not global_client.connected:
                await asyncio.sleep(2)
                continue

            for addr in self.read_addresses:
                try:
                    result = await asyncio.to_thread(global_client.read_holding_registers, addr, 1)
                    if not result.isError():
                        await self.send(json.dumps({"status": "success", "address": addr, "value": result.registers[0]}))
                except Exception as e:
                    print(f"❌ Error reading {addr}: {e}")
                await asyncio.sleep(0.3)



# import asyncio
# import json
# from channels.generic.websocket import AsyncWebsocketConsumer
# from pymodbus.client import ModbusSerialClient

# global_client = None
# global_port = None  # ✅ Store which port was opened


# class PLCConsumer(AsyncWebsocketConsumer):
#     read_addresses = [4105, 4106, 4107]
#     write_queue = asyncio.Queue()

#     async def connect(self):
#         await self.accept()
#         print("✅ WebSocket connected (PLC).")
#         self.reading_task = None
#         self.writing_task = None

#     async def disconnect(self, close_code):
#         global global_client, global_port

#         if self.reading_task:
#             self.reading_task.cancel()
#         if self.writing_task:
#             self.writing_task.cancel()

#         # ❌ DO NOT CLOSE PLC WHEN PAGE RELOADS
#         # ❌ Prevents repeated open/close loops
#         print("⚠️ WebSocket closed — PLC remains active")

#     async def receive(self, text_data):
#         global global_client, global_port
#         data = json.loads(text_data)

#         if data.get("command") == "start_PLC":
#             com_port = data.get("com_port")
#             baud_rate = int(data.get("baud_rate"))
#             bytesize = int(data.get("databit"))
#             stopbits = float(data.get("stopbit"))
#             parity = data.get("parity").upper()

#             # ================================
#             # ✅ FIX 1 — DO NOT RECONNECT AGAIN
#             # ================================
#             if global_client and global_client.connected:
#                 if global_port == com_port:
#                     await self.send(json.dumps({
#                         "status": "success",
#                         "message": "PLC already connected"
#                     }))
#                     print("🔁 Prevented unnecessary reconnect")
#                     return

#             # ================================
#             # ✅ FIX 2 — ONLY CONNECT IF CLOSED
#             # ================================
#             await self.connect_to_plc(com_port, baud_rate, bytesize, stopbits, parity)

#         elif data.get("action") == "write":
#             await self.write_queue.put((data["address"], data["value"]))

#         elif data.get("action") == "read":
#             address = data["address"]
#             value = await self.read_from_plc(address)
#             if value is not None:
#                 await self.send(json.dumps({
#                     "status": "success",
#                     "address": address,
#                     "value": value
#                 }))

#     async def connect_to_plc(self, com_port, baud_rate, bytesize, stopbits, parity):
#         global global_client, global_port

#         print(f"🔄 Connecting to PLC on {com_port} ...")

#         try:
#             global_client = ModbusSerialClient(
#                 port=com_port,
#                 baudrate=baud_rate,
#                 stopbits=stopbits,
#                 bytesize=bytesize,
#                 parity=parity,
#                 timeout=1
#             )

#             success = await asyncio.to_thread(global_client.connect)

#             if success:
#                 print("✅ PLC connected successfully!")
#                 global_port = com_port  # ⬅️ store opened port

#                 await self.send(json.dumps({
#                     "status": "success",
#                     "message": "PLC connected"
#                 }))

#                 if not self.reading_task:
#                     self.reading_task = asyncio.create_task(self.read_loop())

#                 if not self.writing_task:
#                     self.writing_task = asyncio.create_task(self.process_write_queue())

#             else:
#                 await self.send(json.dumps({
#                     "status": "error",
#                     "message": "PLC connection failed"
#                 }))

#         except Exception as e:
#             print(f"❌ PLC connection error: {e}")
#             await self.send(json.dumps({
#                 "status": "error",
#                 "message": str(e)
#             }))

#     async def process_write_queue(self):
#         global global_client
#         while True:
#             address, value = await self.write_queue.get()
#             if not global_client or not global_client.connected:
#                 await asyncio.sleep(1)
#                 continue
#             try:
#                 await asyncio.to_thread(global_client.write_register, address, value)
#             except Exception as e:
#                 print(f"❌ PLC write error: {e}")

#     async def read_from_plc(self, address):
#         global global_client
#         if not global_client or not global_client.connected:
#             return None
#         try:
#             result = await asyncio.to_thread(global_client.read_holding_registers, address, 1)
#             if result.isError():
#                 return None
#             return result.registers[0]
#         except Exception as e:
#             print(f"❌ Read error: {e}")
#             return None

#     async def read_loop(self):
#         global global_client
#         while True:
#             if not global_client or not global_client.connected:
#                 await asyncio.sleep(2)
#                 continue

#             for addr in self.read_addresses:
#                 try:
#                     result = await asyncio.to_thread(global_client.read_holding_registers, addr, 1)
#                     if not result.isError():
#                         await self.send(json.dumps({
#                             "status": "success",
#                             "address": addr,
#                             "value": result.registers[0]
#                         }))
#                 except Exception as e:
#                     print(f"❌ Error reading {addr}: {e}")

#                 await asyncio.sleep(0.3)
