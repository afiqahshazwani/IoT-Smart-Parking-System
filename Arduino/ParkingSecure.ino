#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>
#include "Private.h"
#include <WiFiManager.h>
#include <PubSubClient.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>

// ==========================================
// MOSQUITTO MQTT BROKER CONFIGURATION
// ==========================================

char mqtt_server[64] = "";

WiFiManager wm;

WiFiManagerParameter mqttField(
  "mqtt_server",
  "Mosquitto IP address",
  mqtt_server,
  63
);

const uint16_t mqtt_port = 8883;



// ==========================================
// PARKING 1 - RIGHT
// ==========================================

#define TRIG_1 14
#define ECHO_1 27
#define RED_1 26
#define GREEN_1 25

// ==========================================
// PARKING 2 - LEFT
// ==========================================

#define TRIG_2 13
#define ECHO_2 34
#define RED_2 32
#define GREEN_2 33

// ==========================================
// DISTANCE THRESHOLD
// ==========================================

const int THRESHOLD = 5;

// ==========================================
// MQTT TOPICS
// ==========================================
const char* dashboardTopic =
  "uniKL/smartparking/status";

const char* connectionTopic =
  "smartparking/connection";

// ==========================================
// WIFI AND MQTT CLIENTS
// ==========================================

WiFiClientSecure espClient;
PubSubClient client(espClient);

QueueHandle_t parkingQueue = nullptr;

// ==========================================
// CONNECT TO MQTT BROKER
// ==========================================

bool connectMQTT() {
  Serial.printf("[MQTT] Broker IP: %s:%u\n", mqtt_server, (unsigned)mqtt_port);

  const char* clientID = "ESP32_PARK_01";

  const bool connected = client.connect(
    clientID, connectionTopic, 1, true, "OFFLINE");
  if (connected) {

    if (!client.publish(
          connectionTopic, "ONLINE", true)) {

      espClient.stop();
      return false;
    }

    Serial.println("[MQTT] Broker Connected");

    return true;

  } else {

    Serial.print("[MQTT] Connection Failed. Error: ");
    Serial.println(client.state());

    return false;
  }
}

// ==========================================
// READ ULTRASONIC SENSOR
// ==========================================

int readDistance(int trigPin, int echoPin) {

  // Trigger ultrasonic sensor
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);

  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);

  digitalWrite(trigPin, LOW);

  // Read echo signal
  unsigned long duration =
    pulseIn(echoPin, HIGH, 30000);

  // No echo signal
  if (duration == 0) {
    return -1;
  }

  // Calculate distance without decimal points
  int distance = duration * 0.0343 / 2.0;

  return (distance >= 2 && distance <= 400) ? distance : -1;
}

// ==========================================
// DETERMINE PARKING STATUS
// ==========================================

const char* getParkingStatus(int distance) {

  if (distance < 0) {

    return "NO_SIGNAL";
  }

  if (distance <= THRESHOLD) {

    return "OCCUPIED";
  }

  return "AVAILABLE";
}

// ==========================================
// CONTROL RED AND GREEN LED
// ==========================================

void controlLED(int distance,
                int redLED,
                int greenLED) {

  // No sensor signal
  if (distance < 0) {

    digitalWrite(redLED, LOW);
    digitalWrite(greenLED, LOW);
  }

  // Parking occupied - 5 cm and below
  else if (distance <= THRESHOLD) {

    digitalWrite(redLED, HIGH);
    digitalWrite(greenLED, LOW);
  }

  // Parking available - 6 cm and above
  else {

    digitalWrite(redLED, LOW);
    digitalWrite(greenLED, HIGH);
  }
}

// ==========================================
// DISPLAY BOTH PARKING READINGS
// ==========================================

void displayParking(int distance1,
                    int distance2) {

  char distanceText1[12];
  char distanceText2[12];

  // Format Parking 1 distance
  if (distance1 < 0) {

    snprintf(distanceText1,
             sizeof(distanceText1),
             "--");

  } else {

    snprintf(distanceText1,
             sizeof(distanceText1),
             "%d cm",
             distance1);
  }

  // Format Parking 2 distance
  if (distance2 < 0) {

    snprintf(distanceText2,
             sizeof(distanceText2),
             "--");

  } else {

    snprintf(distanceText2,
             sizeof(distanceText2),
             "%d cm",
             distance2);
  }

  // Display both parking lots together
  Serial.printf(
    "\n"
    "Parking 1 | %-6s | %s\n"
    "Parking 2 | %-6s | %s\n"
    "\n"
    "------------------------------------------\n",
    distanceText1,
    getParkingStatus(distance1),
    distanceText2,
    getParkingStatus(distance2)
  );
}

// ==========================================
// PUBLISH MQTT DATA
// ==========================================
// SEND DATA TO DASHBOARD

int publishDashboard(int d1, int d2) {

  static time_t previous = 0;
  const time_t sampleTime = time(nullptr);
  // A queued sample after reconnect can share a second with the next reading.
  if (sampleTime <= previous) return -1;
  char payload[320];

  char cm1[12] = "null";
  char cm2[12] = "null";

  if (d1 >= 0) {
    snprintf(cm1, sizeof(cm1), "%d", d1);
  }

  if (d2 >= 0) {
    snprintf(cm2, sizeof(cm2), "%d", d2);
  }

  const char* status1 =
    d1 > THRESHOLD ? "VACANT" : getParkingStatus(d1);

  const char* status2 =
    d2 > THRESHOLD ? "VACANT" : getParkingStatus(d2);

  int n = snprintf(
    payload,
    sizeof(payload),

    "{"
    "\"device_id\":\"ESP32_PARK_01\","
    "\"originator\":\"AE-ESP32-PARK01\","
    "\"slot_1\":\"%s\","
    "\"slot_2\":\"%s\","
    "\"dist_1\":%s,"
    "\"dist_2\":%s,"
    "\"ts\":%lu"
    "}",

    status1,
    status2,
    cm1,
    cm2,
    (unsigned long)sampleTime
  );

  if (n < 0 || n >= (int)sizeof(payload)) {
    return false;
  }

  const bool sent = client.publish(dashboardTopic, payload, false);
  if (sent) previous = sampleTime;
  return sent;
}

// WIFI AND MQTT NETWORK TASK
// ==========================================

void networkTask(void* parameter) {

  WiFi.mode(WIFI_STA);

  static char setupPass[25];
  snprintf(setupPass, sizeof(setupPass), "%08lx%08lx%08lx",
           (unsigned long)esp_random(), (unsigned long)esp_random(), (unsigned long)esp_random());
  wm.setConfigPortalTimeout(180);
  wm.setAPCallback([](WiFiManager *manager) {
    Serial.println("Hotspot: SmartParking-Setup");
    Serial.print("Temporary Password: ");
    Serial.println(setupPass);
  });
  Serial.println("[WiFi] Connecting...");
  if (!wm.autoConnect("SmartParking-Setup", setupPass)) {
    Serial.println("[WiFi] Setup timeout. Press EN to try again.");
    vTaskDelete(nullptr);
    return;
  }
  Serial.print("[WiFi] ESP32 IP Address: ");
  Serial.println(WiFi.localIP());
  // The broker IP and certificate must be reissued together by fi.cmd ip.
  configTime(0, 0, "pool.ntp.org", "time.google.com");
  while (time(nullptr) < 1735689600) {
    Serial.println("[TLS] Waiting for NTP (check hotspot Internet)");
    delay(3000);
  }
  espClient.setCACert(LAB_CA);
  espClient.setCertificate(LAB_CERT);
  espClient.setPrivateKey(LAB_KEY);
  client.setBufferSize(512);
  client.setServer(mqtt_server, mqtt_port);
  client.setSocketTimeout(3);

  unsigned long lastWiFiAttempt = millis();
  unsigned long lastMQTTAttempt = 0;

  bool wifiConnected = false;
  bool firstAttempt = true;

  int distances[2];

  for (;;) {

    delay(25);

    unsigned long currentTime = millis();

    // Check WiFi connection
    if (WiFi.status() != WL_CONNECTED) {

      if (wifiConnected) {

        Serial.println("[WiFi] Disconnected");

        espClient.stop();

        wifiConnected = false;
      }

      // Reconnect WiFi every 15 seconds
      if (currentTime - lastWiFiAttempt >= 15000) {

        lastWiFiAttempt = currentTime;

        Serial.println("[WiFi] Reconnecting...");

        WiFi.reconnect();
      }

      continue;
    }

    // Display WiFi connection information
    if (!wifiConnected) {

      wifiConnected = true;
      firstAttempt = true;

      Serial.println("[WiFi] Connected");

      Serial.print("[WiFi] ESP32 IP Address: ");
      Serial.println(WiFi.localIP());
    }

    // Check MQTT connection
    if (!client.connected()) {

      // Reconnect MQTT every 5 seconds
      if (firstAttempt ||
          currentTime - lastMQTTAttempt >= 5000) {

        firstAttempt = false;

        connectMQTT();

        lastMQTTAttempt = millis();
      }

      continue;
    }

    // Maintain MQTT connection
    if (!client.loop()) {
      continue;
    }

    // Receive latest parking data
    if (xQueueReceive(parkingQueue,
                      distances,
                      0) == pdTRUE) {

      // Publish both parking lots to dashboard
      int sent = publishDashboard(
        distances[0],
        distances[1]
      );

      if (sent < 0) continue;
      // Check MQTT publish result
      if (!sent) {

        Serial.println("[MQTT] Publish Failed");

        espClient.stop();

      } else {

        Serial.println("[MQTT] Publish OK");
      }
    }
  }
}

// ==========================================
// SETUP
// ==========================================

void setup() {

  Serial.begin(115200);
  strlcpy(mqtt_server, LAB_IP, sizeof(mqtt_server));

  // Parking 1
  pinMode(TRIG_1, OUTPUT);
  pinMode(ECHO_1, INPUT);
  pinMode(RED_1, OUTPUT);
  pinMode(GREEN_1, OUTPUT);

  // Parking 2
  pinMode(TRIG_2, OUTPUT);
  pinMode(ECHO_2, INPUT);
  pinMode(RED_2, OUTPUT);
  pinMode(GREEN_2, OUTPUT);

  // Initial sensor condition
  digitalWrite(TRIG_1, LOW);
  digitalWrite(TRIG_2, LOW);

  // Turn off all LEDs initially
  digitalWrite(RED_1, LOW);
  digitalWrite(GREEN_1, LOW);

  digitalWrite(RED_2, LOW);
  digitalWrite(GREEN_2, LOW);

  // System header
  Serial.println("==========================================");
  Serial.println("          SMART PARKING SYSTEM");
  Serial.println("==========================================");

  // Start WiFiManager and MQTT
  // The portal shows the certified IP. Wi-Fi credentials are managed separately.
  mqttField.setValue(mqtt_server, 63);
  wm.addParameter(&mqttField);
  wm.setSaveParamsCallback([]() {
    String submitted = mqttField.getValue();
    submitted.trim();
    if (submitted != LAB_IP) {
      Serial.println("[TLS] Keeping the certified broker IP. Use fi.cmd ip and upload again to change it.");
    }
  });

  if (strlen(mqtt_server) > 0) {

    parkingQueue = xQueueCreate(
      1, sizeof(int) * 2
    );

    if (parkingQueue != nullptr) {

      if (xTaskCreate(
            networkTask,
            "NetworkTask",
            16384,
            nullptr,
            1,
            nullptr
          ) != pdPASS) {

        Serial.println("Network task failed");
        Serial.println("Running in offline mode");
      }

    } else {

      Serial.println("Queue creation failed");
      Serial.println("Running in offline mode");
    }

  } else {

    Serial.println("Running in offline mode");
  }
}

// ==========================================
// MAIN LOOP
// ==========================================

void loop() {

  int distances[2];

  // ========================================
  // PARKING 1
  // ========================================

  distances[0] = readDistance(
    TRIG_1,
    ECHO_1
  );

  controlLED(
    distances[0],
    RED_1,
    GREEN_1
  );

  // Prevent ultrasonic interference
  delay(250);

  // ========================================
  // PARKING 2
  // ========================================

  distances[1] = readDistance(
    TRIG_2,
    ECHO_2
  );

  controlLED(
    distances[1],
    RED_2,
    GREEN_2
  );

  // Display both parking readings together
  displayParking(
    distances[0],
    distances[1]
  );

  // Send latest readings to MQTT task
  if (parkingQueue != nullptr) {

    xQueueOverwrite(
      parkingQueue,
      distances
    );
  }

  // Delay before next reading
  delay(750);
}
