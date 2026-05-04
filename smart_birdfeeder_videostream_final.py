import os
import time
import threading
from datetime import datetime

import cv2
import firebase_admin
import RPi.GPIO as GPIO
from flask import Flask, Response, render_template_string
from firebase_admin import credentials, storage
from picamera2 import Picamera2
from ultralytics import YOLO


# =========================
# CONFIG
# =========================
MODEL_PATH = "yolov8n.pt"
CONFIDENCE_THRESHOLD = 0.6
COOLDOWN_SECONDS = 5
CLIP_DURATION_SECONDS = 10
FPS = 20

# Only these classes will trigger the alarm
INTRUDER_CLASSES = {"bird", "cat", "dog", "horse", "sheep", 
"cow", "elephant", "bear", "zebra", "giraffe"}

# GPIO BOARD pin numbering
BUZZER_PIN = 15
SERVO_PIN = 16

# Servo duty cycles
SERVO_LEFT_DUTY = 2.5
SERVO_RIGHT_DUTY = 12.0

# Firebase
FIREBASE_CRED_PATH = "/home/anandita/dev/IoT_birdfeeder/bird-not-squirrel-e279b-firebase-adminsdk-fbsvc-e2bc00fbba.json"
FIREBASE_BUCKET = "bird-not-squirrel-e279b.firebasestorage.app"

# Local video folder
VIDEO_DIR = "clips"

# Streaming
STREAM_HOST = "127.0.0.1"
STREAM_PORT = 5000
STREAM_OUTPUT_WIDTH = 320
STREAM_OUTPUT_HEIGHT = 240
STREAM_WIDTH = 640
STREAM_HEIGHT = 480
STREAM_JPEG_QUALITY = 50
STREAM_FRAME_DELAY = 0.15  # about 6-7 FPS max to viewers


# =========================
# GLOBAL STATE
# =========================
last_intruder_trigger_time = 0
last_bird_trigger_time = 0
recording = False
video_writer = None
recording_end_time = 0
current_video_name = None
current_event_type = None
upload_thread = None

record_lock = threading.Lock()

latest_jpeg = None
jpeg_lock = threading.Lock()

shutdown_event = threading.Event()


# =========================
# FLASK APP
# =========================
app = Flask(__name__)

HTML = """
<!doctype html>
<html>
  <head>
    <title>Bird Feeder Live Stream</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
      body {
        font-family: Arial, sans-serif;
        text-align: center;
        background: #f7f7f7;
        margin: 0;
        padding: 20px;
      }
      h1 {
        margin-bottom: 20px;
      }
      img {
        max-width: 100%;
        height: auto;
        border: 2px solid #333;
        border-radius: 8px;
      }
      .note {
        margin-top: 12px;
        color: #555;
      }
    </style>
  </head>
  <body>
    <h1>Bird Feeder Live Stream</h1>
    <img src="/stream.mjpg" width="320" height="240" alt="Live stream">
    <div class="note">Live annotated feed from the bird feeder camera.</div>
  </body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return "OK", 200


@app.route("/stream.mjpg")
def stream():
    def generate():
        global latest_jpeg
        while not shutdown_event.is_set():
            with jpeg_lock:
                frame = latest_jpeg

            if frame is None:
                time.sleep(0.05)
                continue

            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            )
            time.sleep(STREAM_FRAME_DELAY)

    return Response(
        generate(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


def run_stream_server():
    app.run(
        host=STREAM_HOST,
        port=STREAM_PORT,
        threaded=True,
        debug=False,
        use_reloader=False
    )


# =========================
# GPIO SETUP
# =========================
GPIO.setwarnings(False)
GPIO.setmode(GPIO.BOARD)

GPIO.setup(BUZZER_PIN, GPIO.OUT)
GPIO.setup(SERVO_PIN, GPIO.OUT)

buzzer_pwm = GPIO.PWM(BUZZER_PIN, 440)
servo_pwm = GPIO.PWM(SERVO_PIN, 50)

buzzer_pwm.start(0)
servo_pwm.start(0)


# =========================
# FIREBASE SETUP
# =========================
if not firebase_admin._apps:
    cred = credentials.Certificate(FIREBASE_CRED_PATH)
    firebase_admin.initialize_app(cred, {
        "storageBucket": FIREBASE_BUCKET
    })


# =========================
# FUNCTIONS
# =========================
def ensure_video_dir():
    os.makedirs(VIDEO_DIR, exist_ok=True)


def activate_buzzer(duration=1.5):
    try:
        buzzer_pwm.ChangeDutyCycle(50)
        buzzer_pwm.ChangeFrequency(880)
        time.sleep(duration)
    finally:
        buzzer_pwm.ChangeDutyCycle(0)


def move_servo_once():
    try:
        servo_pwm.ChangeDutyCycle(SERVO_LEFT_DUTY)
        time.sleep(0.6)

        servo_pwm.ChangeDutyCycle(SERVO_RIGHT_DUTY)
        time.sleep(0.6)

        servo_pwm.ChangeDutyCycle(0)
    except Exception as e:
        print(f"Servo error: {e}")


def alarm_actions():
    try:
        buzzer_thread = threading.Thread(
            target=activate_buzzer,
            args=(1.5,),
            daemon=True
        )
        servo_thread = threading.Thread(
            target=move_servo_once,
            daemon=True
        )

        buzzer_thread.start()
        servo_thread.start()

        buzzer_thread.join()
        servo_thread.join()
    except Exception as e:
        print(f"Alarm action error: {e}")


def upload_blob(filename):
    try:
        bucket = storage.bucket()
        blob = bucket.blob(os.path.basename(filename))
        blob.content_type = "video/mp4"
        blob.upload_from_filename(filename)
        blob.patch()
        print(f"Uploaded {filename} to Firebase Storage.")
    except Exception as e:
        print(f"Upload failed for {filename}: {e}")


def start_recording(frame_width, frame_height, event_type):
    global recording, video_writer, recording_end_time, current_video_name, current_event_type

    ensure_video_dir()

    if event_type == "bird":
        current_video_name = os.path.join(VIDEO_DIR, "bird.mp4")
    else:
        current_video_name = os.path.join(VIDEO_DIR, "intruder.mp4")

    current_event_type = event_type

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    video_writer = cv2.VideoWriter(current_video_name, fourcc, FPS, (frame_width, frame_height))

    if not video_writer.isOpened():
        raise RuntimeError("Could not open video writer. Try XVID with .avi instead.")

    recording = True
    recording_end_time = time.time() + CLIP_DURATION_SECONDS
    print(f"Started recording {event_type}: {current_video_name}")


def stop_recording_and_upload():
    global recording, video_writer, current_video_name, current_event_type, upload_thread

    if video_writer is not None:
        video_writer.release()
        video_writer = None

    finished_file = current_video_name
    finished_type = current_event_type

    current_video_name = None
    current_event_type = None
    recording = False

    print(f"Finished recording {finished_type}: {finished_file}")

    if finished_file:
        upload_thread = threading.Thread(target=upload_blob, args=(finished_file,), daemon=True)
        upload_thread.start()



def process_recording(frame):
    with record_lock:
        if recording and video_writer is not None:
            frame_bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            video_writer.write(frame_bgr)

            if time.time() >= recording_end_time:
                stop_recording_and_upload()


def detect_targets(results, model):
    """
    Returns:
      bird_detected: bool
      intruder_detected: bool
      intruder_label: str or None
    """
    bird_detected = False
    intruder_detected = False
    intruder_label = None

    for r in results:
        for box in r.boxes:
            cls_id = int(box.cls[0])
            label = model.names[cls_id]
            conf = float(box.conf[0])

            if conf >= CONFIDENCE_THRESHOLD:
                if label == "bird":
                    bird_detected = True
                elif label in INTRUDER_CLASSES:
                    intruder_detected = True
                    intruder_label = label

    return bird_detected, intruder_detected, intruder_label


def annotate_frame(frame, results, model):
    for r in results:
        for box in r.boxes:
            cls_id = int(box.cls[0])
            label = model.names[cls_id]
            conf = float(box.conf[0])

            if conf >= CONFIDENCE_THRESHOLD:
                x1, y1, x2, y2 = map(int, box.xyxy[0])

                if label in INTRUDER_CLASSES:
                    color = (255, 0, 0)   # intruder in RGB
                elif label == "bird":
                    color = (0, 255, 0)   # bird in RGB
                else:
                    color = (0, 255, 255) # other object in RGB

                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(
                    frame,
                    f"{label} {conf:.2f}",
                    (x1, max(y1 - 10, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    color,
                    2
                )


def update_stream_frame(frame_rgb):
    """
    Convert the current annotated RGB frame into a compressed JPEG
    for the web stream.
    """
    global latest_jpeg
    
    small = cv2.resize(frame_rgb, (STREAM_OUTPUT_WIDTH, STREAM_OUTPUT_HEIGHT))
    frame_bgr = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
    
    ok, buffer = cv2.imencode(
        ".jpg",
        frame_bgr,
        [int(cv2.IMWRITE_JPEG_QUALITY), STREAM_JPEG_QUALITY]
    )

    if ok:
        with jpeg_lock:
            latest_jpeg = buffer.tobytes()


def main():
    global last_intruder_trigger_time, last_bird_trigger_time, recording

    model = YOLO(MODEL_PATH)

    picam2 = Picamera2()
    config = picam2.create_preview_configuration(
        main={"size": (640, 480), "format": "RGB888"}
    )
    picam2.configure(config)
    picam2.start()

    print("Smart birdfeeder started. Press ESC to quit.")
    print(f"Intruder classes: {INTRUDER_CLASSES}")

    try:
        while True:
            frame = picam2.capture_array()

            results = model(frame, verbose=False)
            annotate_frame(frame, results, model)

            bird_detected, intruder_detected, intruder_label = detect_targets(results, model)
            current_time = time.time()

            # Intruder takes priority over bird
            if intruder_detected and (current_time - last_intruder_trigger_time > COOLDOWN_SECONDS):
                print(f"INTRUDER DETECTED: {intruder_label}")
                last_intruder_trigger_time = current_time

                threading.Thread(target=alarm_actions, daemon=True).start()

                with record_lock:
                    if not recording:
                        h, w, _ = frame.shape
                        start_recording(w, h, "intruder")

            elif bird_detected and (current_time - last_bird_trigger_time > COOLDOWN_SECONDS):
                print("BIRD DETECTED")
                last_bird_trigger_time = current_time

                with record_lock:
                    if not recording:
                        h, w, _ = frame.shape
                        start_recording(w, h, "bird")

            process_recording(frame)

            display_frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            cv2.imshow("Bird Feeder Monitor", display_frame)

            if cv2.waitKey(1) == 27:
                break

    except KeyboardInterrupt:
        print("Stopping...")

    finally:
        with record_lock:
            if recording:
                stop_recording_and_upload()

        picam2.stop()
        cv2.destroyAllWindows()
        buzzer_pwm.stop()
        servo_pwm.stop()
        GPIO.cleanup()


if __name__ == "__main__":
    main()
