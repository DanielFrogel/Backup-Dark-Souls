#define save_backup 5
#define load_backup 6

void setup(){

  pinMode(save_backup, INPUT_PULLUP);
  pinMode(load_backup, INPUT_PULLUP);
  
  Serial.begin(9600);
  delay(100);
}

void loop(){

  if (digitalRead(save_backup) == LOW){
    Serial.println("save");
    delay(500);
  }

  if (digitalRead(load_backup) == LOW){
    Serial.println("load");
    delay(500);
  }

  delay(100);
}
