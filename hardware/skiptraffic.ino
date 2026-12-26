#include <Wire.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define WATER_PIN 34

#define GREEN_LED 26
#define YELLOW_LED 27
#define RED_LED 14
#define BUZZER_PIN 25

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64

Adafruit_MPU6050 mpu;

Adafruit_SSD1306 display(
  SCREEN_WIDTH,
  SCREEN_HEIGHT,
  &Wire,
  -1
);

// Sample Pune coordinates; these are not live GPS coordinates.
const float latitude = 18.5204;
const float longitude = 73.8567;

float impactValue = 0;
float gravityBaseline = 9.81;
int waterLevel = 0;

bool impactDetected = false;
bool waterDetected = false;

unsigned long lastImpactTime = 0;
unsigned long impactUntil = 0;
unsigned long lastReportTime = 0;

const float IMPACT_THRESHOLD = 3.5;
const int WATER_THRESHOLD = 65;

void setup() {
  Serial.begin(115200);

  pinMode(GREEN_LED, OUTPUT);
  pinMode(YELLOW_LED, OUTPUT);
  pinMode(RED_LED, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);

  digitalWrite(GREEN_LED, LOW);
  digitalWrite(YELLOW_LED, LOW);
  digitalWrite(RED_LED, LOW);
  digitalWrite(BUZZER_PIN, LOW);

  Wire.begin(21, 22);

  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println("OLED ERROR");
    while (true) {
      delay(100);
    }
  }

  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.println("SKIPTRAFFIC");
  display.println("Initializing...");
  display.display();

  if (!mpu.begin()) {
    Serial.println("MPU6050 ERROR");
    display.clearDisplay();
    display.setCursor(0, 0);
    display.println("MPU6050 ERROR");
    display.display();
    while (true) {
      delay(100);
    }
  }

  mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
  mpu.setGyroRange(MPU6050_RANGE_500_DEG);
  mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);

  float total = 0;
  for (int i = 0; i < 100; i++) {
    sensors_event_t a, g, temp;
    mpu.getEvent(&a, &g, &temp);

    float magnitude = sqrt(
      a.acceleration.x * a.acceleration.x +
      a.acceleration.y * a.acceleration.y +
      a.acceleration.z * a.acceleration.z
    );

    total += magnitude;
    delay(10);
  }
  gravityBaseline = total / 100.0;

  Serial.println("SKIPTRAFFIC NODE READY");
  Serial.println("GPS: SIMULATED");

  display.clearDisplay();
  display.setCursor(0, 0);
  display.println("SKIPTRAFFIC READY");
  display.println("Impact monitoring");
  display.println("Water monitoring");
  display.println("GPS: SIMULATED");
  display.display();
  delay(1500);
}

void readImpact() {
  sensors_event_t a, g, temp;
  mpu.getEvent(&a, &g, &temp);

  float magnitude = sqrt(
    a.acceleration.x * a.acceleration.x +
    a.acceleration.y * a.acceleration.y +
    a.acceleration.z * a.acceleration.z
  );

  impactValue = abs(magnitude - gravityBaseline);
  unsigned long now = millis();

  if (impactValue < IMPACT_THRESHOLD) {
    gravityBaseline = 0.98 * gravityBaseline + 0.02 * magnitude;
  }

  if (impactValue >= IMPACT_THRESHOLD && now - lastImpactTime >= 1500) {
    lastImpactTime = now;
    impactUntil = now + 1200;
    Serial.println("POTENTIAL ROAD IMPACT!");
    tone(BUZZER_PIN, 2000, 250);
  }

  impactDetected = (now < impactUntil);
}

void readWater() {
  int raw = analogRead(WATER_PIN);
  waterLevel = map(raw, 0, 4095, 0, 100);
  waterLevel = constrain(waterLevel, 0, 100);
  waterDetected = waterLevel >= WATER_THRESHOLD;
}

void updateLEDs() {
  digitalWrite(GREEN_LED, LOW);
  digitalWrite(YELLOW_LED, LOW);
  digitalWrite(RED_LED, LOW);

  if (impactDetected) {
    digitalWrite(RED_LED, HIGH);
  } else if (waterDetected) {
    digitalWrite(YELLOW_LED, HIGH);
  } else {
    digitalWrite(GREEN_LED, HIGH);
  }
}

void updateDisplay() {
  display.clearDisplay();
  display.setTextSize(1);
  display.setCursor(0, 0);

  display.println("SKIPTRAFFIC NODE");
  display.println("----------------");
  display.print("Impact: ");
  display.print(impactValue, 2);
  display.println(" m/s2");
  display.print("Water: ");
  display.print(waterLevel);
  display.println("%");
  display.println("----------------");

  if (impactDetected) {
    display.println("ROAD IMPACT!");
    display.println("Potential hazard");
  } else if (waterDetected) {
    display.println("WATER WARNING");
  } else {
    display.println("ROAD STATUS: CLEAR");
  }

  display.println("GPS: SIMULATED");
  display.display();
}

void sendReport() {
  String hazard = "NONE";
  String severity = "LOW";

  if (impactDetected) {
    hazard = "POTENTIAL_ROAD_IMPACT";
    severity = "HIGH";
  } else if (waterDetected) {
    hazard = "WATER_WARNING";
    severity = "MEDIUM";
  }

  Serial.println("{");
  Serial.print("\"device_id\":\"SKIPTRAFFIC_ESP32\",");
  Serial.println();
  Serial.print("\"hazard\":\"");
  Serial.print(hazard);
  Serial.println("\",");
  Serial.print("\"severity\":\"");
  Serial.print(severity);
  Serial.println("\",");
  Serial.print("\"impact_mps2\":");
  Serial.print(impactValue, 2);
  Serial.println(",");
  Serial.print("\"water_level\":");
  Serial.print(waterLevel);
  Serial.println(",");
  Serial.print("\"latitude\":");
  Serial.print(latitude, 6);
  Serial.println(",");
  Serial.print("\"longitude\":");
  Serial.print(longitude, 6);
  Serial.println(",");
  Serial.println("\"location_source\":\"SIMULATED\"");
  Serial.println("}");
  Serial.println("----------------------");
}

void loop() {
  readImpact();
  readWater();

  updateLEDs();
  updateDisplay();

  if (millis() - lastReportTime >= 2000) {
    lastReportTime = millis();
    sendReport();
  }

  delay(50);
}
