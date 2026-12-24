// WalkWise signal device - Cytron Maker Feather AIoT S3 (ESP32-S3)
//
// Receives the pedestrian signal state from the WalkWise controller (laptop) over MQTT
// and drives:
//   - pedestrian RED / GREEN LEDs   (green flashes during the clearance phase)
//   - TM1637 4-digit display        (countdown until DON'T WALK)
//   - on-board piezo buzzer         (accessible ticking during WALK / CLEARANCE)
//   - on-board RGB LED              (connection status)
//
// FAIL-SAFE: if messages from the controller stop (Wi-Fi, broker or laptop failure), the
// device never starts a new WALK. A crossing already in progress is finished on the
// device's own timer (so nobody is caught in the road by a sudden red), then the signal
// stays at DON'T WALK and the display shows "OFF" until the link returns.
//
// Libraries (Arduino IDE > Library Manager):
//   PubSubClient (Nick O'Leary), ArduinoJson (Benoit Blanchon, v7), TM1637 (Avishay Orpaz)
// Board: "Cytron Maker Feather AIoT S3" (esp32 by Espressif Systems)

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <TM1637Display.h>

#include "config.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Copy secrets.example.h to secrets.h and fill in your Wi-Fi and MQTT settings"
#endif

enum Signal { SIG_RED, SIG_GREEN, SIG_GREEN_FLASHING };

WiFiClient net;
PubSubClient mqtt(net);
TM1637Display display(PIN_TM_CLK, PIN_TM_DIO);

// --- latest command from the controller ----------------------------------------
Signal commanded = SIG_RED;
unsigned long lastSignalMs = 0;     // when the last signal message arrived
bool heardController = false;       // at least one signal message received
bool controllerOnline = true;       // false when the broker reports the laptop gone
bool requestPending = false;
bool fallbackMode = false;          // controller is in fixed-time mode (camera down)
unsigned long phaseEndMs = 0;       // end of the current WALK / CLEARANCE phase
unsigned long countdownEndMs = 0;   // when DON'T WALK returns

// --- what the device is actually showing ---------------------------------------------
Signal shown = SIG_RED;
bool lastLinkOk = false;
bool buzzerWasGreen = false;         // to beep once when the light turns green
long lastWarnSecond = 0;             // last countdown second that got a warning beep
unsigned long lastStatusMs = 0;
unsigned long lastMqttAttemptMs = 0;
unsigned long lastWifiAttemptMs = 0;
long lastDisplayCode = -999;
uint32_t lastRgb = 0xFFFFFFFF;
String clientId;

// "OFF" on the TM1637
const uint8_t SEGS_OFF[] = {
  0,
  SEG_A | SEG_B | SEG_C | SEG_D | SEG_E | SEG_F,   // O
  SEG_A | SEG_E | SEG_F | SEG_G,                   // F
  SEG_A | SEG_E | SEG_F | SEG_G,                   // F
};
const uint8_t SEGS_DASHES[] = {SEG_G, SEG_G, SEG_G, SEG_G};
const uint8_t SEGS_BLANK[] = {0, 0, 0, 0};

const char *signalName(Signal s) {
  switch (s) {
    case SIG_GREEN: return "GREEN";
    case SIG_GREEN_FLASHING: return "GREEN_FLASHING";
    default: return "RED";
  }
}

Signal parseSignal(const char *s) {
  if (strcmp(s, "GREEN") == 0) return SIG_GREEN;
  if (strcmp(s, "GREEN_FLASHING") == 0) return SIG_GREEN_FLASHING;
  return SIG_RED;  // anything unexpected is treated as DON'T WALK
}

// True once `now` has reached `deadline` (safe across millis() overflow).
bool reached(unsigned long now, unsigned long deadline) {
  return (long)(now - deadline) >= 0;
}

bool linkOk(unsigned long now) {
  return mqtt.connected() && heardController && controllerOnline &&
         (now - lastSignalMs) < LINK_TIMEOUT_MS;
}

// ------------------------------------------------------------------------------------
// MQTT
// ------------------------------------------------------------------------------------

void publishStatus() {
  if (!mqtt.connected()) return;
  unsigned long now = millis();
  JsonDocument doc;
  doc["online"] = true;
  doc["signal"] = signalName(shown);
  doc["link"] = linkOk(now) ? "ok" : "lost";
  doc["mode"] = fallbackMode ? "fallback" : "camera";
  doc["rssi"] = WiFi.RSSI();
  doc["uptime_s"] = now / 1000;
  doc["ip"] = WiFi.localIP().toString();
  char buf[256];
  serializeJson(doc, buf, sizeof(buf));
  mqtt.publish(TOPIC_DEVICE_STATUS, buf, true);  // retained: dashboard sees latest status
  lastStatusMs = now;
}

void onMessage(char *topic, byte *payload, unsigned int length) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, length)) return;  // ignore malformed messages
  unsigned long now = millis();

  if (strcmp(topic, TOPIC_SIGNAL) == 0) {
    commanded = parseSignal(doc["signal"] | "RED");
    float remaining = doc["remaining_s"] | 0.0f;
    float countdown = doc["countdown_s"] | 0.0f;
    phaseEndMs = now + (unsigned long)(remaining * 1000.0f);
    countdownEndMs = now + (unsigned long)(countdown * 1000.0f);
    requestPending = doc["request_pending"] | false;
    fallbackMode = strcmp(doc["mode"] | "camera", "fallback") == 0;
    lastSignalMs = now;
    heardController = true;
  } else if (strcmp(topic, TOPIC_CONTROLLER_STATUS) == 0) {
    controllerOnline = doc["online"] | false;
    if (!controllerOnline) Serial.println("Controller reported offline");
  }
}

void maintainNetwork(unsigned long now) {
  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastWifiAttemptMs > 15000) {  // auto-reconnect usually handles this
      lastWifiAttemptMs = now;
      Serial.println("Wi-Fi: connecting...");
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }
    return;
  }
  if (mqtt.connected() || now - lastMqttAttemptMs < 2000) return;

  lastMqttAttemptMs = now;
  Serial.printf("MQTT: connecting to %s:%d ... ", MQTT_HOST, MQTT_PORT);
  const char *will = "{\"online\":false}";  // broker publishes this if we vanish
  bool ok = strlen(MQTT_USER) > 0
      ? mqtt.connect(clientId.c_str(), MQTT_USER, MQTT_PASS, TOPIC_DEVICE_STATUS, 1, true, will)
      : mqtt.connect(clientId.c_str(), TOPIC_DEVICE_STATUS, 1, true, will);
  if (!ok) {
    Serial.printf("failed (state %d)\n", mqtt.state());
    return;
  }
  Serial.println("connected");
  mqtt.subscribe(TOPIC_SIGNAL, 0);
  mqtt.subscribe(TOPIC_CONTROLLER_STATUS, 1);
  publishStatus();
}

// ------------------------------------------------------------------------------------
// Signal logic and outputs
// ------------------------------------------------------------------------------------

void updateSignal(unsigned long now) {
  if (linkOk(now)) {
    shown = commanded;
    return;
  }
  // Fail-safe: never start a crossing; finish one in progress on the local timer.
  if (shown == SIG_GREEN && reached(now, phaseEndMs)) shown = SIG_GREEN_FLASHING;
  if (shown != SIG_RED && reached(now, countdownEndMs)) shown = SIG_RED;
}

void driveLights(unsigned long now) {
  bool flashOn = ((now / FLASH_HALF_PERIOD_MS) % 2) == 0;
  bool green = shown == SIG_GREEN || (shown == SIG_GREEN_FLASHING && flashOn);
  digitalWrite(PIN_PED_RED, shown == SIG_RED ? HIGH : LOW);
  digitalWrite(PIN_PED_GREEN, green ? HIGH : LOW);
}

void updateDisplay(unsigned long now) {
  // code: >= 0 seconds countdown, -1 dashes, -2 blank, -3 "OFF"
  long code;
  if (shown != SIG_RED) {
    code = reached(now, countdownEndMs) ? 0 : (long)((countdownEndMs - now + 999) / 1000);
    if (code > 9999) code = 9999;
  } else if (!linkOk(now)) {
    code = -3;
  } else if (requestPending) {
    code = ((now / 500) % 2 == 0) ? -1 : -2;  // blinking dashes: crossing requested
  } else {
    code = -1;
  }
  if (code == lastDisplayCode) return;  // only talk to the display when it changes
  lastDisplayCode = code;
  if (code >= 0) display.showNumberDec(code, false);
  else if (code == -1) display.setSegments(SEGS_DASHES);
  else if (code == -2) display.setSegments(SEGS_BLANK);
  else display.setSegments(SEGS_OFF);
}

// One beep when the light turns green, then a warning beep on each of the last
// BUZZER_WARN_LAST_S seconds of the countdown (3, 2, 1 - same numbers as the display).
void updateBuzzer(unsigned long now) {
  bool greenNow = shown != SIG_RED;
  bool justTurnedGreen = greenNow && !buzzerWasGreen;
  buzzerWasGreen = greenNow;
  if (!greenNow) {
    lastWarnSecond = 0;
    return;
  }
  if (!BUZZER_ENABLED) return;

  if (justTurnedGreen) {
    tone(PIN_BUZZER, BUZZER_FREQ_HZ, BUZZER_START_BEEP_MS);
    return;
  }
  if (reached(now, countdownEndMs)) return;
  long secondsLeft = (long)((countdownEndMs - now + 999) / 1000);  // as on the display
  // != (not <) so a countdown that is extended (late arrival) warns again at the new end
  if (secondsLeft <= BUZZER_WARN_LAST_S && secondsLeft != lastWarnSecond) {
    lastWarnSecond = secondsLeft;
    tone(PIN_BUZZER, BUZZER_FREQ_HZ, BUZZER_WARN_BEEP_MS);
  }
}

// On-board RGB LED: blue blink = joining Wi-Fi, yellow = no broker,
// red = no messages from the controller, green = all good.
void updateStatusLed(unsigned long now) {
  uint8_t r = 0, g = 0, b = 0;
  if (WiFi.status() != WL_CONNECTED) {
    b = ((now / 300) % 2) ? RGB_LEVEL : 0;
  } else if (!mqtt.connected()) {
    r = RGB_LEVEL; g = RGB_LEVEL;
  } else if (!linkOk(now)) {
    r = RGB_LEVEL;
  } else {
    g = RGB_LEVEL;
  }
  uint32_t rgb = ((uint32_t)r << 16) | ((uint32_t)g << 8) | b;
  if (rgb != lastRgb) {
    neopixelWrite(RGB_BUILTIN, r, g, b);
    lastRgb = rgb;
  }
}

// ------------------------------------------------------------------------------------

void setup() {
  Serial.begin(115200);

  // Safe state first: DON'T WALK.
  pinMode(PIN_PED_RED, OUTPUT);
  pinMode(PIN_PED_GREEN, OUTPUT);
  digitalWrite(PIN_PED_RED, HIGH);
  digitalWrite(PIN_PED_GREEN, LOW);

  // Buzzer pin held LOW (silent) before powering the buzzer: a floating pin can pick up
  // noise (e.g. Wi-Fi bursts) and make the buzzer click. tone() returns it to this level.
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  pinMode(PIN_VP_EN, OUTPUT);        // power for buzzer + RGB LED
  digitalWrite(PIN_VP_EN, HIGH);

  display.setBrightness(DISPLAY_BRIGHTNESS);
  display.setSegments(SEGS_DASHES);

  clientId = "walkwise-signal-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWifiAttemptMs = millis();

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(10);     // broker notices a dead device within ~15 s
  mqtt.setSocketTimeout(2);  // don't freeze the lights for long if the broker is down

  Serial.println("WalkWise signal device starting (DON'T WALK)");
}

void loop() {
  unsigned long now = millis();
  maintainNetwork(now);
  mqtt.loop();

  Signal before = shown;
  updateSignal(now);
  bool ok = linkOk(now);
  if (shown != before || ok != lastLinkOk) {
    Serial.printf("Signal: %s  link: %s%s\n", signalName(shown), ok ? "ok" : "LOST",
                  fallbackMode ? "  (controller in fixed-time mode)" : "");
    lastLinkOk = ok;
    publishStatus();  // report changes straight away
  }

  driveLights(now);
  updateDisplay(now);
  updateBuzzer(now);
  updateStatusLed(now);

  if (now - lastStatusMs >= STATUS_INTERVAL_MS) publishStatus();
  delay(2);
}
