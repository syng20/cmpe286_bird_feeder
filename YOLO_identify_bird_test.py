from ultralytics import YOLO
from picamera2 import Picamera2
import cv2
import time

model = YOLO("yolov8n.pt")

picam2 = Picamera2()
picam2.configure(picam2.create_preview_configuration(main={"size": (640, 480), "format": "RGB888"}))
picam2.start()

last_trigger_time = 0
cooldown = 5  # seconds

while True:
    frame = picam2.capture_array()

    results = model(frame)

    intruder_detected = False

    for r in results:
        for box in r.boxes:
            cls_id = int(box.cls[0])
            label = model.names[cls_id]
            conf = float(box.conf[0])

            if conf > 0.5:
                x1, y1, x2, y2 = map(int, box.xyxy[0])

                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                cv2.putText(frame, f"{label} {conf:.2f}",
                            (x1, y1 - 10),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.6, (0, 255, 0), 2)

                if label != "bird":
                    intruder_detected = True

    current_time = time.time()
    if intruder_detected and (current_time - last_trigger_time > cooldown):
        print("INTRUDER DETECTED!")
        last_trigger_time = current_time

    cv2.imshow("Bird Feeder Monitor", frame)
    if cv2.waitKey(1) == 27:
        break

cv2.destroyAllWindows()
