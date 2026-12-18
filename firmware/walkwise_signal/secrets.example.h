// Copy this file to "secrets.h" (same folder) and fill in your own values.
// secrets.h is listed in .gitignore so your passwords never go to GitHub.
#pragma once

#define WIFI_SSID      "your-wifi-or-phone-hotspot"
#define WIFI_PASSWORD  "your-wifi-password"

// The MQTT broker: during development, the IP address of the laptop running Mosquitto
// (on the same Wi-Fi / hotspot); later, the address of the GCP broker.
#define MQTT_HOST      "192.168.43.50"
#define MQTT_PORT      1883
#define MQTT_USER      ""   // leave empty if the broker allows anonymous access
#define MQTT_PASS      ""
