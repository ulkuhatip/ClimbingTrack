#include <Wire.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// --- OLED Настройки ---
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);

// --- Пинове (според твоето свързване) ---
#define RST_PIN    D12
#define SS_PIN     D4
#define TRIG_PIN   D0
#define ECHO_PIN   D1
#define JOY_X_PIN  A0
#define JOY_Y_PIN  A1
#define JOY_SW_PIN D14
#define BUZZER_PIN D15

MFRC522 mfrc522(SS_PIN, RST_PIN);

// --- Твоите RFID UID номера ---
const String UID_USER1 = "62 68 5B 51";
const String UID_USER2 = "E0 54 45 58";
const String NAME_USER1 = "User 1";
const String NAME_USER2 = "User 2";

// --- Прагове за ЛИЦЕВИ ОПОРИ (в cm) ---
// Сензорът сочи право нагоре под гърдите!
const float DOWN_THRESHOLD_CM = 18.0;  // под това = долу (близо до пода)
const float UP_THRESHOLD_CM   = 32.0;  // над това = горе (изпънати ръце)

// --- Състояния ---
enum AppState {
  STATE_LOGIN,
  STATE_MENU,
  STATE_WORKOUT,
  STATE_LAST_RESULT
};

AppState currentState = STATE_LOGIN;
String activeUser = "";

int menuIndex = 0;
const int MENU_ITEMS = 3;
const char* menuLabels[MENU_ITEMS] = {"Start Push-Ups", "Last Result", "Logout"};

// --- Данни за тренировката ---
int repCount = 0;
bool isDownPosition = false;
unsigned long workoutStartMs = 0;
unsigned long repStartMs = 0;
float minDistThisRep = 999.0;

int lastReps = 0;
float lastDurationSec = 0.0;
String lastUser = "-";

unsigned long lastJoyMoveMs = 0;
unsigned long lastBtnPressMs = 0;
unsigned long lastMeasureMs = 0;
float currentDistance = 0.0;

// --- Помощни функции ---
void beep(int ms = 100) {
  digitalWrite(BUZZER_PIN, HIGH);
  delay(ms);
  digitalWrite(BUZZER_PIN, LOW);
}

void doubleBeep() {
  beep(100);
  delay(80);
  beep(100);
}

bool buttonPressed() {
  if (digitalRead(JOY_SW_PIN) == LOW && millis() - lastBtnPressMs > 300) {
    lastBtnPressMs = millis();
    return true;
  }
  return false;
}

float readDistanceCm() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  long duration = pulseIn(ECHO_PIN, HIGH, 30000);
  if (duration == 0) return -1.0;
  return (duration * 0.0343) / 2.0;
}

String getCardUID() {
  String uidStr = "";
  for (byte i = 0; i < mfrc522.uid.size; i++) {
    if (mfrc522.uid.uidByte[i] < 0x10) uidStr += "0";
    uidStr += String(mfrc522.uid.uidByte[i], HEX);
    if (i < mfrc522.uid.size - 1) uidStr += " ";
  }
  uidStr.toUpperCase();
  return uidStr;
}

// --- Екрани на OLED ---
void showLoginScreen(String msg = "Scan RFID card...") {
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(2);
  display.setCursor(10, 6);
  display.println("ClimbTrack");
  display.setTextSize(1);
  display.setCursor(6, 36);
  display.println(msg);
  display.display();
}

void showMenuScreen() {
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print("User: ");
  display.println(activeUser);
  display.drawLine(0, 11, 128, 11, SSD1306_WHITE);

  for (int i = 0; i < MENU_ITEMS; i++) {
    display.setCursor(4, 18 + i * 15);
    display.print(i == menuIndex ? "> " : "  ");
    display.println(menuLabels[i]);
  }
  display.display();
}

void showWorkoutScreen() {
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print(activeUser);
  display.print(" | ");
  if (currentDistance > 0) {
    display.print(currentDistance, 0);
    display.print("cm ");
    display.println(isDownPosition ? "[DOWN]" : "[UP]");
  } else {
    display.println("--");
  }

  display.setTextSize(3);
  display.setCursor(46, 18);
  display.print(repCount);

  display.setTextSize(1);
  display.setCursor(8, 52);
  display.println("Press SW to finish");
  display.display();
}

void showLastResultScreen() {
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.println("=== Last Result ===");
  display.setCursor(0, 18);
  display.print("User: ");
  display.println(lastUser);
  display.setCursor(0, 30);
  display.print("Push-Ups: ");
  display.println(lastReps);
  display.setCursor(0, 42);
  display.print("Time: ");
  display.print(lastDurationSec, 1);
  display.println(" s");
  display.setCursor(0, 56);
  display.println("Press SW for menu");
  display.display();
}

void setup() {
  Serial.begin(115200);
  delay(500);

  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(JOY_SW_PIN, INPUT_PULLUP);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);

  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println("OLED ne e nameren!");
  }

  SPI.begin(SCK, MISO, MOSI, SS_PIN);
  mfrc522.PCD_Init();
  delay(50);

  Serial.println("ClimbTrack Push-Up Test Ready!");
  showLoginScreen();
}

void loop() {
  switch (currentState) {

    case STATE_LOGIN: {
      if (!mfrc522.PICC_IsNewCardPresent()) return;
      if (!mfrc522.PICC_ReadCardSerial()) return;

      String uid = getCardUID();
      Serial.print("Scanned UID: ");
      Serial.println(uid);

      if (uid == UID_USER1) {
        activeUser = NAME_USER1;
        beep(150);
        currentState = STATE_MENU;
        menuIndex = 0;
        showMenuScreen();
      } else if (uid == UID_USER2) {
        activeUser = NAME_USER2;
        beep(150);
        currentState = STATE_MENU;
        menuIndex = 0;
        showMenuScreen();
      } else {
        showLoginScreen("Unknown card!");
        beep(300);
        delay(1200);
        showLoginScreen();
      }

      mfrc522.PICC_HaltA();
      mfrc522.PCD_StopCrypto1();
      break;
    }

    case STATE_MENU: {
      int yVal = analogRead(JOY_Y_PIN);

      if (millis() - lastJoyMoveMs > 250) {
        if (yVal < 1000) {
          menuIndex = (menuIndex - 1 + MENU_ITEMS) % MENU_ITEMS;
          lastJoyMoveMs = millis();
          showMenuScreen();
        } else if (yVal > 3000) {
          menuIndex = (menuIndex + 1) % MENU_ITEMS;
          lastJoyMoveMs = millis();
          showMenuScreen();
        }
      }

      if (buttonPressed()) {
        beep(80);
        if (menuIndex == 0) {
          repCount = 0;
          isDownPosition = false;
          minDistThisRep = 999.0;
          workoutStartMs = millis();
          repStartMs = millis();
          currentState = STATE_WORKOUT;
          Serial.println("--- START WORKOUT ---");
          showWorkoutScreen();
        } else if (menuIndex == 1) {
          currentState = STATE_LAST_RESULT;
          showLastResultScreen();
        } else if (menuIndex == 2) {
          activeUser = "";
          currentState = STATE_LOGIN;
          showLoginScreen();
        }
      }
      break;
    }

    case STATE_WORKOUT: {
      if (millis() - lastMeasureMs >= 120) {
        lastMeasureMs = millis();
        currentDistance = readDistanceCm();

        // > 2.0 cm избягва "сляпата зона" на HC-SR04
        if (currentDistance > 2.0 && currentDistance < 200.0) {
          if (currentDistance < minDistThisRep) {
            minDistThisRep = currentDistance;
          }

          if (!isDownPosition && currentDistance <= DOWN_THRESHOLD_CM) {
            isDownPosition = true;
          } else if (isDownPosition && currentDistance >= UP_THRESHOLD_CM) {
            isDownPosition = false;
            repCount++;
            float repTimeSec = (millis() - repStartMs) / 1000.0;
            beep(90);

            Serial.print("REP #");
            Serial.print(repCount);
            Serial.print(" | minDist: ");
            Serial.print(minDistThisRep, 1);
            Serial.print(" cm | time: ");
            Serial.print(repTimeSec, 2);
            Serial.println(" s");

            minDistThisRep = 999.0;
            repStartMs = millis();
          }
        }
        showWorkoutScreen();
      }

      if (buttonPressed()) {
        lastUser = activeUser;
        lastReps = repCount;
        lastDurationSec = (millis() - workoutStartMs) / 1000.0;

        Serial.print("SUMMARY,");
        Serial.print(lastUser);
        Serial.print(",");
        Serial.print(lastReps);
        Serial.print(",");
        Serial.println(lastDurationSec, 1);

        doubleBeep();
        currentState = STATE_LAST_RESULT;
        showLastResultScreen();
      }
      break;
    }

    case STATE_LAST_RESULT: {
      if (buttonPressed()) {
        beep(80);
        currentState = STATE_MENU;
        showMenuScreen();
      }
      break;
    }
  }
}