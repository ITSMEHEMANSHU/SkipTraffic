# SkipTraffic Hardware Prototype

ESP32-based road-condition monitor. It reads impact data from an MPU6050 and
water level from a potentiometer, signals the current status with LEDs and a
buzzer, and shows readings on an OLED. Sensor reports are printed as JSON to
the Serial Monitor; backend and map integration are not included.

## Components and wiring

| Component | ESP32 connection |
|---|---|
| MPU6050 SDA / OLED SDA | GPIO 21 |
| MPU6050 SCL / OLED SCL | GPIO 22 |
| Potentiometer output | GPIO 34 |
| Green / yellow / red LEDs | GPIO 26 / 27 / 14, with 220Ω resistors |
| Buzzer | GPIO 25 |
| MPU6050 and OLED power | 3.3V and GND |

The MPU6050 and OLED share the I2C bus. Connect all grounds together.

## Build and run

Install the libraries listed in [`libraries.txt`](./libraries.txt), connect the
components, and upload [`skiptraffic.ino`](./skiptraffic.ino) to an ESP32.
Open Serial Monitor at 115200 baud to view status and JSON reports (every two
seconds).

The prototype uses the potentiometer as a simulated water sensor and fixed
sample Pune coordinates as simulated GPS. Impact and water thresholds are
prototype values and require calibration with real sensors and mounting.