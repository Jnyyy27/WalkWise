// WalkWise signal device - settings (Cytron Maker Feather AIoT S3, ESP32-S3)
#pragma once

// ---------------------------------------------------------------------------------
// Pins. Board pin numbers come from the ESP32 Arduino core's
// variants/cytron_maker_feather_aiot_s3/pins_arduino.h
// ---------------------------------------------------------------------------------
const int PIN_PED_RED   = 10;   // header pin A0 / GPIO10 -> 220-330 ohm -> red LED -> GND
const int PIN_PED_GREEN = 9;    // header pin A1 / GPIO9  -> 220-330 ohm -> green LED -> GND
const int PIN_TM_CLK    = 6;    // header pin A2 / GPIO6  -> TM1637 CLK
const int PIN_TM_DIO    = 5;    // header pin A3 / GPIO5  -> TM1637 DIO

// On-board parts (fixed by the board design)
const int PIN_VP_EN  = VP_EN;   // GPIO11: must be HIGH to power the buzzer and RGB LED
const int PIN_BUZZER = BUZZER;  // GPIO12: piezo buzzer (the board has a mute switch)

// ---------------------------------------------------------------------------------
// MQTT topics - must match config.TOPIC_PREFIX in edge/config.py
// ---------------------------------------------------------------------------------
#define TOPIC_PREFIX            "walkwise/crossing1"
#define TOPIC_SIGNAL            TOPIC_PREFIX "/signal"
#define TOPIC_DEVICE_STATUS     TOPIC_PREFIX "/device/status"
#define TOPIC_CONTROLLER_STATUS TOPIC_PREFIX "/controller/status"

// ---------------------------------------------------------------------------------
// Behaviour
// ---------------------------------------------------------------------------------
// No signal message for this long = link lost -> fail-safe. The laptop sends one every
// second, so 3 s tolerates a couple of dropped messages.
const unsigned long LINK_TIMEOUT_MS     = 3000;
const unsigned long STATUS_INTERVAL_MS  = 5000;   // device status heartbeat
const unsigned long FLASH_HALF_PERIOD_MS = 250;   // green flashing during clearance (2 Hz)

// Accessible audio signal (helps visually impaired pedestrians):
//   one beep when the pedestrian light turns green ("you may cross"),
//   silent while crossing,
//   a short beep on each of the last BUZZER_WARN_LAST_S seconds (in step with the
//   display: 3, 2, 1) as a warning that the light is about to turn red,
//   silent during DON'T WALK.
const bool          BUZZER_ENABLED       = true;
const unsigned int  BUZZER_FREQ_HZ       = 2000;
const unsigned long BUZZER_START_BEEP_MS = 300;   // the "green now" beep
const unsigned long BUZZER_WARN_BEEP_MS  = 100;   // each warning beep
const long          BUZZER_WARN_LAST_S   = 3;     // warning beeps on the last N seconds

const uint8_t DISPLAY_BRIGHTNESS = 5;   // TM1637: 0 (dim) .. 7 (bright)
const uint8_t RGB_LEVEL          = 20;  // on-board RGB status LED brightness (0-255)
