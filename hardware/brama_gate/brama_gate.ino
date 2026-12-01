#include <Servo.h>

const uint8_t CHANNELS = 2;
const uint8_t SERVO_PINS[CHANNELS] = {9, 10};
const uint8_t GREEN_LED_PIN = 5;
const uint8_t RED_LED_PIN = 6;
const int CLOSED_ANGLE = 0;
const int OPEN_ANGLE = 90;
const unsigned long HOLD_OPEN_MS = 5000;
const unsigned long STEP_MS = 8;
const uint8_t MAX_LINE = 32;

Servo barriers[CHANNELS];
int currentAngle[CHANNELS];
int targetAngle[CHANNELS];
unsigned long openedAt[CHANNELS];
unsigned long lastStepAt = 0;
char line[MAX_LINE + 1];
uint8_t lineLength = 0;

void setup() {
  Serial.begin(115200);
  pinMode(GREEN_LED_PIN, OUTPUT);
  pinMode(RED_LED_PIN, OUTPUT);
  for (uint8_t i = 0; i < CHANNELS; i++) {
    barriers[i].attach(SERVO_PINS[i]);
    barriers[i].write(CLOSED_ANGLE);
    currentAngle[i] = CLOSED_ANGLE;
    targetAngle[i] = CLOSED_ANGLE;
    openedAt[i] = 0;
  }
  updateLights();
  Serial.println("READY BRAMA");
}

void loop() {
  readCommands();
  moveBarriers();
  closeExpiredBarriers();
  updateLights();
}

void readCommands() {
  while (Serial.available() > 0) {
    char symbol = (char)Serial.read();
    if (symbol == '\n') {
      line[lineLength] = '\0';
      handleCommand(line);
      lineLength = 0;
    } else if (symbol != '\r' && lineLength < MAX_LINE) {
      line[lineLength++] = symbol;
    }
  }
}

void handleCommand(const char *command) {
  if (strcmp(command, "PING") == 0) {
    Serial.println("PONG");
    return;
  }
  int channel = 0;
  if (sscanf(command, "OPEN %d", &channel) == 1 && channel >= 1 && channel <= CHANNELS) {
    uint8_t index = channel - 1;
    targetAngle[index] = OPEN_ANGLE;
    openedAt[index] = millis();
    Serial.print("OK ");
    Serial.println(channel);
    return;
  }
  Serial.println("ERR");
}

void moveBarriers() {
  if (millis() - lastStepAt < STEP_MS) {
    return;
  }
  lastStepAt = millis();
  for (uint8_t i = 0; i < CHANNELS; i++) {
    if (currentAngle[i] < targetAngle[i]) {
      currentAngle[i]++;
    } else if (currentAngle[i] > targetAngle[i]) {
      currentAngle[i]--;
    } else {
      continue;
    }
    barriers[i].write(currentAngle[i]);
  }
}

void closeExpiredBarriers() {
  for (uint8_t i = 0; i < CHANNELS; i++) {
    if (targetAngle[i] == OPEN_ANGLE && millis() - openedAt[i] >= HOLD_OPEN_MS) {
      targetAngle[i] = CLOSED_ANGLE;
    }
  }
}

void updateLights() {
  bool anyOpen = false;
  for (uint8_t i = 0; i < CHANNELS; i++) {
    if (currentAngle[i] != CLOSED_ANGLE || targetAngle[i] != CLOSED_ANGLE) {
      anyOpen = true;
    }
  }
  digitalWrite(GREEN_LED_PIN, anyOpen ? HIGH : LOW);
  digitalWrite(RED_LED_PIN, anyOpen ? LOW : HIGH);
}
