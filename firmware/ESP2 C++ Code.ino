#include <Wire.h>
#include <Adafruit_INA219.h>
#include <LiquidCrystal_I2C.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Adafruit_Sensor.h>
#include <SPI.h>
#include <ACAN2515.h>
#include <ESP32Servo.h>

// ============ CAN BUS SETTINGS ============
#define CAN_CS_PIN       5   // Chip Select pin for MCP2515
#define CAN_INT_PIN      4   // Interrupt pin for MCP2515
#define CAN_SCK_PIN      18  // SPI SCK pin
#define CAN_MOSI_PIN     13  // SPI MOSI pin
#define CAN_MISO_PIN     19  // SPI MISO pin
#define CAN_SPEED        500000UL  // CAN bus speed (500 kbps)
#define CAN_ID           0x100  // Default CAN ID for this device
#define CAN_QUARTZ_FREQ  8000000UL  // 8 MHz crystal frequency

// ============ I2C DEVICE SETTINGS ============
// LCD I2C Settings
#define LCD_SDA         8  // SDA pin for LCD
#define LCD_SCL         9  // SCL pin for LCD
#define LCD_ADDRESS     0x27  // LCD I2C address
#define LCD_COLUMNS     20
#define LCD_ROWS        4

// INA219 I2C Settings
#define INA219_SDA      38  // SDA pin for INA219
#define INA219_SCL      39  // SCL pin for INA219
#define INA219_ADDRESS  0x40  // Default INA219 address

// ============ PIN DEFINITIONS ============
// Battery Voltage Sensor
#define BATTERY_VOLTAGE_PIN  20  // Battery voltage sensor pin (30k/7.5k divider)

// DS18B20 Temperature Sensor
#define DS18B20_PIN           15  // OneWire pin for DS18B20

// Engine Temperature Sensor (2-pin thermistor)
#define ENGINE_TEMP_PIN       12  // Analog pin for engine temperature sensor

// HK1100C Pressure Sensor
#define PRESSURE_SENSOR_PIN   16  // Analog pin for pressure sensor

// MQ-02 Smoke/Gas Sensor
#define SMOKE_SENSOR_PIN      17  // Analog pin for smoke sensor

// MOSFET Fan Control
#define FAN_CONTROL_PIN       14  // PWM pin for MOSFET fan control

// Buzzer
#define BUZZER_PIN            21  // Digital pin for buzzer

// Servo Motor for Throttle Body
#define THROTTLE_SERVO_PIN    2  // PWM pin for servo motor

// ============ SERVO PARAMETERS ============
#define SERVO_MIN_ANGLE       0     // Minimum angle (closed)
#define SERVO_MAX_ANGLE       180   // Maximum angle (fully open)
#define SERVO_DEFAULT_ANGLE   0     // Default angle (closed)

// ============ I2C BUS INITIALIZATION ============
TwoWire I2C_LCD = TwoWire(0);   // I2C bus 0 for LCD
TwoWire I2C_INA = TwoWire(1);   // I2C bus 1 for INA219

// ============ OBJECT INITIALIZATION ============
Adafruit_INA219 ina219;
LiquidCrystal_I2C lcd(LCD_ADDRESS, LCD_COLUMNS, LCD_ROWS);
OneWire oneWire(DS18B20_PIN);
DallasTemperature sensors(&oneWire);
ACAN2515 can(CAN_CS_PIN, SPI, CAN_INT_PIN);
Servo throttleServo;

// ============ VOLTAGE SENSOR PARAMETERS ============
#define BATTERY_DIVIDER_RATIO  5.0
#define ADC_REFERENCE_VOLTAGE   3.3
#define ADC_BIT_RESOLUTION      4095.0

// ============ ENGINE TEMPERATURE SENSOR PARAMETERS ============
#define THERMISTOR_NOMINAL     100000.0
#define TEMPERATURE_NOMINAL    25.0
#define B_COEFFICIENT          3435.0
#define SERIES_RESISTOR        10000.0
#define USE_NTC_THERMISTOR     false

// ============ FAN CONTROL PARAMETERS ============
#define FAN_OFF_TEMP           30.0
#define FAN_MIN_TEMP           35.0
#define FAN_MAX_TEMP           60.0
#define FAN_MIN_SPEED          30
#define FAN_MAX_SPEED          255

// ============ BUZZER PARAMETERS ============
#define BUZZER_ACTIVE_HIGH     true
#define BUZZER_INTERVAL        1000

// ============ PRESSURE CONVERSION ============
#define KPA_TO_BAR             0.01
#define KPA_TO_PSI             0.145038

// ============ CAN BUS VARIABLES ============
bool canInitialized = false;
unsigned long lastCanSendTime = 0;
const unsigned long CAN_SEND_INTERVAL = 500;
unsigned long canTxCount = 0;
unsigned long canRxCount = 0;
unsigned long canErrorCount = 0;

// ============ GLOBAL VARIABLES ============
float batteryVoltage = 0;
float batteryCurrent = 0;
float power = 0;
float energy = 0;
unsigned long lastEnergyTime = 0;

float temperature = 0;
float engineTemperature = 25.0;
float pressure = 0;
float pressureBar = 0;
float pressurePsi = 0;
int pressureRaw = 0;
int smokeRaw = 0;
float smokeLevel = 0;

int fanSpeed = 0;
bool fanRunning = false;
unsigned long lastFanCheck = 0;
const unsigned long FAN_CHECK_INTERVAL = 1000;

bool buzzerState = false;
unsigned long lastBuzzerToggle = 0;
bool buzzerEnabled = true;
bool warningActive = false;

int throttleAngle = SERVO_DEFAULT_ANGLE;
bool throttleAutoMode = false;
unsigned long lastThrottleUpdate = 0;
const unsigned long THROTTLE_UPDATE_INTERVAL = 100;

bool ina219Initialized = false;
bool ds18b20Initialized = false;
bool lcdInitialized = false;

int currentScreen = 0;
unsigned long lastScreenSwitch = 0;
const unsigned long SCREEN_SWITCH_INTERVAL = 3000;

// ============ FUNCTION PROTOTYPES ============
void updateEnergy();
float readBatteryVoltage();
void readINA219Data();
bool initINA219();
void initLCD();
void readTemperature();
float readEngineTemperature();
void readPressure();
void readSmoke();
void updateLCD();
void updateFanControl();
void setFanSpeed(int speed);
void buzzerControl(bool state);
void buzzerBeep(int duration);
void checkWarnings();
bool initCAN();
void sendCANData();
void processCANMessage();
void printCANStatus();
void initServo();
void setThrottleAngle(int angle);
void updateThrottle();
void processSerialCommands();

// ============ FUNCTION DEFINITIONS ============

// Initialize Servo
void initServo() {
    Serial.println("\nInitializing Throttle Servo...");
    throttleServo.attach(THROTTLE_SERVO_PIN);
    throttleServo.write(SERVO_DEFAULT_ANGLE);
    throttleAngle = SERVO_DEFAULT_ANGLE;
}

// Set Throttle Angle
void setThrottleAngle(int angle) {
    angle = constrain(angle, SERVO_MIN_ANGLE, SERVO_MAX_ANGLE);
    throttleAngle = angle;
    throttleServo.write(angle);
}

// Update Throttle (for auto mode)
void updateThrottle() {
    if (millis() - lastThrottleUpdate < THROTTLE_UPDATE_INTERVAL) return;
    lastThrottleUpdate = millis();
    
    if (throttleAutoMode) {
        if (engineTemperature > 80.0) {
            int newAngle = map(engineTemperature, 80, 120, 30, 180);
            setThrottleAngle(constrain(newAngle, SERVO_MIN_ANGLE, SERVO_MAX_ANGLE));
        } else if (engineTemperature < 60.0) {
            setThrottleAngle(0);
        }
    }
}

// Process Serial Commands from Python Dashboard
void processSerialCommands() {
    if (Serial.available() > 0) {
        String command = Serial.readStringUntil('\n');
        command.trim();
        
        if (command.startsWith("THROTTLE:")) {
            int angle = command.substring(9).toInt();
            setThrottleAngle(angle);
            throttleAutoMode = false;
        }
        else if (command.startsWith("AUTO:")) {
            int mode = command.substring(5).toInt();
            throttleAutoMode = (mode == 1);
            if (throttleAutoMode) {
                updateThrottle();
            } else {
                setThrottleAngle(0);
            }
        }
    }
}

// Initialize CAN Bus with ACAN2515
bool initCAN() {
    Serial.println("\nInitializing ACAN2515 CAN Bus...");
    
    SPI.begin(CAN_SCK_PIN, CAN_MISO_PIN, CAN_MOSI_PIN, CAN_CS_PIN);
    pinMode(CAN_CS_PIN, OUTPUT);
    digitalWrite(CAN_CS_PIN, HIGH);
    pinMode(CAN_INT_PIN, INPUT_PULLUP);
    
    ACAN2515Settings settings(CAN_SPEED, CAN_QUARTZ_FREQ);
    settings.mRequestedMode = ACAN2515Settings::NormalMode;
    
    can.begin(settings, [] { can.isr(); });
    
    Serial.println("CAN Bus initialized successfully!");
    canInitialized = true;
    return true;
}

// Print CAN Status to Serial Monitor
void printCANStatus() {
    Serial.println("--- CAN Bus Status ---");
    Serial.printf("  Status: %s\n", canInitialized ? "ACTIVE" : "INACTIVE");
    Serial.printf("  CAN ID: 0x%03X\n", CAN_ID);
    Serial.printf("  Speed: %d kbps\n", CAN_SPEED / 1000);
    Serial.printf("  TX Count: %lu\n", canTxCount);
    Serial.printf("  RX Count: %lu\n", canRxCount);
    Serial.printf("  Errors: %lu\n", canErrorCount);
    Serial.println("----------------------");
}

// Send CAN Data
void sendCANData() {
    if (!canInitialized) return;
    
    uint32_t sendData[2];
    
    uint16_t voltInt = (uint16_t)(batteryVoltage * 100.0);
    uint16_t currentInt = (uint16_t)(batteryCurrent * 100.0);
    uint16_t tempInt = (uint16_t)(temperature * 10.0);
    uint16_t engineTempInt = (uint16_t)(engineTemperature * 10.0);
    
    sendData[0] = (voltInt << 16) | currentInt;
    sendData[1] = (tempInt << 16) | engineTempInt;
    
    CANMessage msg;
    msg.id = CAN_ID;
    msg.len = 8;
    msg.data[0] = (sendData[0] >> 24) & 0xFF;
    msg.data[1] = (sendData[0] >> 16) & 0xFF;
    msg.data[2] = (sendData[0] >> 8) & 0xFF;
    msg.data[3] = sendData[0] & 0xFF;
    msg.data[4] = (sendData[1] >> 24) & 0xFF;
    msg.data[5] = (sendData[1] >> 16) & 0xFF;
    msg.data[6] = (sendData[1] >> 8) & 0xFF;
    msg.data[7] = sendData[1] & 0xFF;
    
    bool result = can.tryToSend(msg);
    if (result) {
        canTxCount++;
    } else {
        canErrorCount++;
    }
}

// Process Received CAN Messages
void processCANMessage() {
    if (!canInitialized) return;
    
    CANMessage msg;
    if (can.receive(msg)) {
        canRxCount++;
        if (msg.id == CAN_ID + 1 && msg.len >= 2) {
            uint8_t command = msg.data[0];
            uint8_t value = msg.data[1];
            
            switch(command) {
                case 0x01:
                    setFanSpeed(value);
                    break;
                case 0x02:
                    buzzerControl(value > 0);
                    break;
                case 0x03:
                    buzzerEnabled = (value > 0);
                    break;
                case 0x04:
                    setThrottleAngle(value);
                    throttleAutoMode = false;
                    break;
                case 0x05:
                    throttleAutoMode = (value > 0);
                    if (!throttleAutoMode) setThrottleAngle(0);
                    break;
                default:
                    break;
            }
        }
    }
}

// Initialize INA219 on separate I2C bus
bool initINA219() {
    Serial.println("\nInitializing INA219 on I2C bus 1...");
    I2C_INA.begin(INA219_SDA, INA219_SCL, 400000);
    delay(100);
    
    Serial.print("Scanning INA219 I2C bus...");
    bool deviceFound = false;
    for(uint8_t addr = 1; addr < 127; addr++) {
        I2C_INA.beginTransmission(addr);
        if(I2C_INA.endTransmission() == 0) {
            Serial.printf("\nFound I2C device at address: 0x%02X\n", addr);
            if(addr == INA219_ADDRESS) {
                deviceFound = true;
            }
        }
    }
    
    if (!deviceFound) {
        Serial.println("\nINA219 not found at address 0x40!");
        return false;
    }
    
    Wire = I2C_INA;
    
    if (!ina219.begin()) {
        Serial.println("Failed to initialize INA219 chip");
        return false;
    }
    
    ina219.setCalibration_32V_2A();
    Wire = I2C_LCD;
    return true;
}

// Initialize LCD Display
void initLCD() {
    Serial.println("\nInitializing 20x4 LCD on I2C bus 0...");
    I2C_LCD.begin(LCD_SDA, LCD_SCL, 400000);
    delay(100);
    
    Wire = I2C_LCD;
    
    Serial.print("Scanning LCD I2C bus...");
    bool deviceFound = false;
    for(uint8_t addr = 1; addr < 127; addr++) {
        Wire.beginTransmission(addr);
        if(Wire.endTransmission() == 0) {
            Serial.printf("\nFound I2C device at address: 0x%02X\n", addr);
            if(addr == LCD_ADDRESS) {
                deviceFound = true;
            }
        }
    }
    
    if (!deviceFound) {
        Serial.println("\nLCD not found at address 0x27!");
        lcdInitialized = false;
        return;
    }
    
    lcd.init();
    lcd.backlight();
    lcd.clear();
    lcdInitialized = true;
    Serial.println("20x4 LCD initialized successfully!");
}

// Read Battery Voltage
float readBatteryVoltage() {
    int raw = analogRead(BATTERY_VOLTAGE_PIN);
    float adcVoltage = (raw / ADC_BIT_RESOLUTION) * ADC_REFERENCE_VOLTAGE;
    return adcVoltage * BATTERY_DIVIDER_RATIO;
}

// Read INA219 Data
void readINA219Data() {
    if (!ina219Initialized) return;
    Wire = I2C_INA;
    float current_mA = ina219.getCurrent_mA();
    batteryCurrent = current_mA / 1000.0;
    if (batteryCurrent < 0.001) batteryCurrent = 0;
    Wire = I2C_LCD;
}

// Read DS18B20 Temperature
void readTemperature() {
    if (!ds18b20Initialized) return;
    sensors.requestTemperatures();
    temperature = sensors.getTempCByIndex(0);
    if (temperature == DEVICE_DISCONNECTED_C) {
        temperature = -127.0;
    }
}

// Read Engine Temperature
float readEngineTemperature() {
    int raw = analogRead(ENGINE_TEMP_PIN);
    float adcVoltage = (raw / ADC_BIT_RESOLUTION) * ADC_REFERENCE_VOLTAGE;
    
    if (adcVoltage <= 0.001 || adcVoltage >= (ADC_REFERENCE_VOLTAGE - 0.001)) {
        return 25.0;
    }
    
    float resistance = SERIES_RESISTOR * ((ADC_REFERENCE_VOLTAGE / adcVoltage) - 1.0);
    if (resistance <= 0 || resistance > 1000000) {
        return 25.0;
    }
    
    float tempCelsius;
    #if USE_NTC_THERMISTOR
        float tempKelvin = 1.0 / (1.0 / (TEMPERATURE_NOMINAL + 273.15) + 
                                  (1.0 / B_COEFFICIENT) * log(resistance / THERMISTOR_NOMINAL));
        tempCelsius = tempKelvin - 273.15;
    #else
        float alpha = 0.004;
        tempCelsius = TEMPERATURE_NOMINAL + ((resistance / THERMISTOR_NOMINAL) - 1.0) / alpha;
    #endif
    
    if (tempCelsius < -40.0) tempCelsius = -40.0;
    if (tempCelsius > 150.0) tempCelsius = 150.0;
    return tempCelsius;
}

// Read HK1100C Pressure Sensor
void readPressure() {
    pressureRaw = analogRead(PRESSURE_SENSOR_PIN);
    float voltage = (pressureRaw / ADC_BIT_RESOLUTION) * ADC_REFERENCE_VOLTAGE;
    pressure = (voltage - 0.5) * 25.0;
    if (pressure < 0) pressure = 0;
    if (pressure > 100) pressure = 100;
    pressureBar = pressure * KPA_TO_BAR;
}

// Read MQ-02 Smoke Sensor
void readSmoke() {
    smokeRaw = analogRead(SMOKE_SENSOR_PIN);
    float voltage = (smokeRaw / ADC_BIT_RESOLUTION) * ADC_REFERENCE_VOLTAGE;
    smokeLevel = (voltage / ADC_REFERENCE_VOLTAGE) * 100.0;
    if (smokeLevel < 0) smokeLevel = 0;
    if (smokeLevel > 100) smokeLevel = 100;
}

// Set Fan Speed
void setFanSpeed(int speed) {
    fanSpeed = constrain(speed, 0, 255);
    analogWrite(FAN_CONTROL_PIN, fanSpeed);
    fanRunning = (fanSpeed > 0);
}

// Update Fan Control
void updateFanControl() {
    if (millis() - lastFanCheck < FAN_CHECK_INTERVAL) return;
    lastFanCheck = millis();
    
    int newSpeed = 0;
    if (engineTemperature > -40 && engineTemperature < 150) {
        if (engineTemperature <= FAN_OFF_TEMP) {
            newSpeed = 0;
        } else if (engineTemperature >= FAN_MAX_TEMP) {
            newSpeed = FAN_MAX_SPEED;
        } else if (engineTemperature >= FAN_MIN_TEMP) {
            float tempRange = FAN_MAX_TEMP - FAN_MIN_TEMP;
            float speedRange = FAN_MAX_SPEED - FAN_MIN_SPEED;
            float tempFraction = (engineTemperature - FAN_MIN_TEMP) / tempRange;
            newSpeed = FAN_MIN_SPEED + (int)(tempFraction * speedRange);
        }
    }
    if (fanRunning && newSpeed < 10) {
        newSpeed = 0;
    }
    setFanSpeed(newSpeed);
}

// Buzzer Control
void buzzerControl(bool state) {
    digitalWrite(BUZZER_PIN, state ? HIGH : LOW);
    buzzerState = state;
}

// Buzzer Beep
void buzzerBeep(int duration) {
    buzzerControl(true);
    delay(duration);
    buzzerControl(false);
}

// Check Warnings
void checkWarnings() {
    bool warning = false;
    if (engineTemperature > 95.0) warning = true;
    else if (engineTemperature > 85.0) warning = true;
    else if (temperature > 65.0) warning = true;
    else if (smokeLevel > 50) warning = true;
    else if (batteryVoltage > 0 && batteryVoltage < 11.0) warning = true;
    else if (pressure > 90.0) warning = true;
    else if (pressure < 10.0 && pressure > 0) warning = true;
    
    warningActive = warning;
    
    if (warning && buzzerEnabled) {
        if (millis() - lastBuzzerToggle > BUZZER_INTERVAL) {
            buzzerState = !buzzerState;
            buzzerControl(buzzerState);
            lastBuzzerToggle = millis();
        }
    } else {
        if (buzzerState) {
            buzzerControl(false);
        }
    }
}

// Update LCD Display - 4 screens
void updateLCD() {
    if (!lcdInitialized) return;
    
    if (millis() - lastScreenSwitch > SCREEN_SWITCH_INTERVAL) {
        currentScreen = (currentScreen + 1) % 4;
        lastScreenSwitch = millis();
        lcd.clear();
    }
    
    char buffer[21];
    
    if (currentScreen == 0) {
        lcd.setCursor(0, 0);
        lcd.print("=== BATT & CURRENT ===");
        snprintf(buffer, sizeof(buffer), "Batt: %5.2f V", batteryVoltage);
        lcd.setCursor(0, 1);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "Curr: %5.2f A", batteryCurrent);
        lcd.setCursor(0, 2);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "Fan:  %3d%%", (fanSpeed * 100) / 255);
        lcd.setCursor(0, 3);
        lcd.print(buffer);
    } else if (currentScreen == 1) {
        lcd.setCursor(0, 0);
        lcd.print("=== POWER & ENGINE ===");
        snprintf(buffer, sizeof(buffer), "Power: %5.1f W", power);
        lcd.setCursor(0, 1);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "Energy:%5.2f Wh", energy);
        lcd.setCursor(0, 2);
        lcd.print(buffer);
        if (engineTemperature > -40 && engineTemperature < 150) {
            snprintf(buffer, sizeof(buffer), "Eng:  %5.1f C", engineTemperature);
        } else {
            snprintf(buffer, sizeof(buffer), "Eng:  --.- C");
        }
        lcd.setCursor(0, 3);
        lcd.print(buffer);
    } else if (currentScreen == 2) {
        lcd.setCursor(0, 0);
        lcd.print("=== PRESS & SMOKE ===");
        snprintf(buffer, sizeof(buffer), "Press: %5.1f kPa", pressure);
        lcd.setCursor(0, 1);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "bar:   %5.3f bar", pressureBar);
        lcd.setCursor(0, 2);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "Smoke: %5.1f %%", smokeLevel);
        lcd.setCursor(0, 3);
        lcd.print(buffer);
    } else {
        lcd.setCursor(0, 0);
        lcd.print("=== CAN & AMBIENT ===");
        snprintf(buffer, sizeof(buffer), "Status: %s", canInitialized ? "ACTIVE " : "INACTIVE");
        lcd.setCursor(0, 1);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "Ambient: %5.1f C", temperature);
        lcd.setCursor(0, 2);
        lcd.print(buffer);
        snprintf(buffer, sizeof(buffer), "TX:%4lu RX:%4lu", canTxCount, canRxCount);
        lcd.setCursor(0, 3);
        lcd.print(buffer);
    }
}

// Update Energy
void updateEnergy() {
    unsigned long currentTime = millis();
    if (lastEnergyTime == 0) {
        lastEnergyTime = currentTime;
        return;
    }
    float deltaHours = (currentTime - lastEnergyTime) / 3600000.0;
    if (deltaHours > 0 && deltaHours < 1.0) {
        energy += power * deltaHours;
    }
    lastEnergyTime = currentTime;
}

void setup() {
    Serial.begin(115200);
    delay(1000);
    
    Serial.println("========================================");
    Serial.println("   TRACTOR MCU UNIT");
    Serial.println("   Tractor Monitoring & Control System");
    Serial.println("========================================\n");
    
    I2C_LCD.begin(LCD_SDA, LCD_SCL, 400000);
    I2C_INA.begin(INA219_SDA, INA219_SCL, 400000);
    Wire = I2C_LCD;
    
    initLCD();
    delay(500);
    
    ina219Initialized = initINA219();
    if (!ina219Initialized) {
        Serial.println("WARNING: INA219 not detected!");
    }
    
    canInitialized = initCAN();
    if (!canInitialized) {
        Serial.println("WARNING: CAN Bus not initialized!");
    }
    
    initServo();
    
    sensors.begin();
    ds18b20Initialized = true;
    Serial.println("DS18B20 temperature sensor initialized");
    
    analogReadResolution(12);
    analogSetAttenuation(ADC_11db);
    
    pinMode(BATTERY_VOLTAGE_PIN, INPUT);
    pinMode(ENGINE_TEMP_PIN, INPUT);
    pinMode(PRESSURE_SENSOR_PIN, INPUT);
    pinMode(SMOKE_SENSOR_PIN, INPUT);
    
    pinMode(FAN_CONTROL_PIN, OUTPUT);
    analogWrite(FAN_CONTROL_PIN, 0);
    
    pinMode(BUZZER_PIN, OUTPUT);
    buzzerControl(false);
    
    Serial.println("Testing buzzer...");
    buzzerBeep(200);
    delay(200);
    buzzerBeep(200);
    
    printCANStatus();
    
    engineTemperature = readEngineTemperature();
    Serial.printf("Initial Engine Temperature: %.1f°C\n", engineTemperature);
    
    if (lcdInitialized) {
        lcd.clear();
        lcd.setCursor(0, 0);
        lcd.print("Tractor MCU UNIT");
        lcd.setCursor(0, 1);
        lcd.print("System Ready!");
        lcd.setCursor(0, 2);
        lcd.print("All Sensors OK");
        lcd.setCursor(0, 3);
        lcd.print(canInitialized ? "CAN: ACTIVE" : "CAN: FAIL");
    }
    
    Serial.println("\n========================================");
    Serial.println("TRACTOR MCU UNIT - Hardware Configuration:");
    Serial.println("  INA219    - I2C Bus 1: SDA=GPIO38, SCL=GPIO39");
    Serial.println("  LCD 20x4  - I2C Bus 0: SDA=GPIO8, SCL=GPIO9");
    Serial.println("  DS18B20   - OneWire: GPIO15");
    Serial.println("  Engine Temp - ADC: GPIO12");
    Serial.println("  HK1100C   - Analog: GPIO16");
    Serial.println("  MQ-02     - Analog: GPIO17");
    Serial.println("  Batt Volt - ADC: GPIO20");
    Serial.println("  Fan Ctrl  - PWM:  GPIO14");
    Serial.println("  Buzzer    - GPIO21");
    Serial.println("  Throttle  - Servo: GPIO2");
    Serial.println("  MCP2515   - SCK: GPIO18, MOSI: GPIO13, MISO: GPIO19, CS: GPIO5, INT: GPIO4");
    Serial.println("========================================\n");
    Serial.println("System Ready!");
    Serial.println("========================================\n");
    
    delay(2000);
}

void loop() {
    processSerialCommands();
    
    if (ina219Initialized) {
        readINA219Data();
    }
    
    batteryVoltage = readBatteryVoltage();
    engineTemperature = readEngineTemperature();
    readTemperature();
    readPressure();
    readSmoke();
    
    power = batteryVoltage * batteryCurrent;
    
    updateEnergy();
    updateFanControl();
    checkWarnings();
    updateThrottle();
    
    if (canInitialized && millis() - lastCanSendTime > CAN_SEND_INTERVAL) {
        sendCANData();
        lastCanSendTime = millis();
    }
    
    if (canInitialized) {
        processCANMessage();
    }
    
    updateLCD();
    
    // ===== FORMATTED DATA FOR PYTHON DASHBOARD =====
    static unsigned long lastDataPrint = 0;
    if (millis() - lastDataPrint > 2000) {
        Serial.println("--- TRACTOR DATA ---");
        Serial.printf("Battery V: %.2f V\n", batteryVoltage);
        Serial.printf("Current: %.2f A\n", batteryCurrent);
        Serial.printf("Power: %.2f W\n", power);
        Serial.printf("Energy: %.2f Wh\n", energy);
        Serial.printf("Ambient Temp: %.1f C\n", temperature);
        Serial.printf("Engine Temp: %.1f C\n", engineTemperature);
        Serial.printf("Pressure: %.1f kPa\n", pressure);
        Serial.printf("Smoke: %.1f %%\n", smokeLevel);
        Serial.printf("Fan Speed: %d (%.1f%%)\n", fanSpeed, (fanSpeed / 255.0) * 100);
        Serial.printf("Throttle: %d°\n", throttleAngle);
        Serial.printf("CAN Status: %s\n", canInitialized ? "ACTIVE" : "INACTIVE");
        Serial.printf("CAN TX: %lu | RX: %lu | Errors: %lu\n", canTxCount, canRxCount, canErrorCount);
        Serial.println("--- END DATA ---\n");
        lastDataPrint = millis();
    }
    
    static unsigned long lastDebugPrint = 0;
    if (millis() - lastDebugPrint > 10000) {
        Serial.println("--- System Status ---");
        Serial.printf("Free Heap: %d bytes\n", ESP.getFreeHeap());
        Serial.println("----------------------\n");
        lastDebugPrint = millis();
    }
    
    delay(100);
}