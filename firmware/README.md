# WalkWise signal device (Maker Feather AIoT S3)

The Maker Feather S3 is the pedestrian signal head. It receives the signal state from the
WalkWise controller over MQTT and drives:

| Output | Behaviour |
|---|---|
| Red LED | DON'T WALK |
| Green LED | WALK (steady), then CLEARANCE (flashing, 2 Hz) |
| TM1637 display | `----` when red · blinking `----` when a crossing is requested · countdown in seconds during WALK/CLEARANCE · `OFF` when the link to the controller is lost |
| Buzzer (on board) | one beep when the light turns green, then a warning beep on each of the last 3 seconds before red (in step with the display: 3, 2, 1). An accessible signal for visually impaired pedestrians; the board's mute switch turns it off |
| RGB LED (on board) | blue blinking = joining Wi-Fi · yellow = no MQTT broker · red = no messages from the controller · green = all good |

## Fail-safe
If messages from the controller stop for 3 s (Wi-Fi, broker or laptop failure), the device:
1. **never starts a new WALK**,
2. **finishes a crossing that is already in progress** using its own timer (people already
   in the road are not suddenly shown red),
3. then stays at **DON'T WALK** with `OFF` on the display until the link returns.

The broker also publishes the device's *last will* (`{"online": false}`) if it loses power,
so the controller and dashboard know it is offline.

## Parts
- Cytron Maker Feather AIoT S3 + USB-C cable
- 1 × red LED, 1 × green LED, 2 × 220–330 Ω resistors
- 1 × TM1637 4-digit display module
- Breadboard + jumper wires

## Wiring
| From | To |
|---|---|
| Pin **A0 / GPIO10** | 220 Ω → **red LED** long leg (+); short leg (−) → GND |
| Pin **A1 / GPIO9** | 220 Ω → **green LED** long leg (+); short leg (−) → GND |
| Pin **A2 / GPIO6** | TM1637 **CLK** |
| Pin **A3 / GPIO5** | TM1637 **DIO** |
| **3V3** | TM1637 **VCC** |
| **GND** | TM1637 **GND**, LED short legs |

The buzzer (GPIO12) and RGB LED (GPIO46) are on the board. The firmware powers them by
setting GPIO11 (VP_EN) high. To use different pins, change them at the top of
`walkwise_signal/config.h`.

## Software setup (Arduino IDE)
1. **Board:** Boards Manager → install **esp32 by Espressif Systems**. Then
   *Tools → Board → esp32 → Cytron Maker Feather AIoT S3*.
2. **Libraries:** Library Manager → install:
   - **PubSubClient** by Nick O'Leary
   - **ArduinoJson** by Benoit Blanchon (version 7)
   - **TM1637** by Avishay Orpaz
3. **Secrets:** copy `walkwise_signal/secrets.example.h` to `walkwise_signal/secrets.h`
   and fill in the Wi-Fi name/password and the broker IP (the laptop's IP, see
   `broker/README.md`). `secrets.h` is git-ignored.
4. Open `walkwise_signal/walkwise_signal.ino` and click **Upload**.
5. Open the Serial Monitor (115200 baud) to see Wi-Fi/MQTT status and signal changes.

The Maker Feather S3 only supports **2.4 GHz** Wi-Fi. If you're using a phone hotspot, set
it to 2.4 GHz (often called "maximise compatibility").
