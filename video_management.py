# using code from https://github.com/Arijit1080/Send-Image-from-Raspberry-Pi-to-Firebase-Storage/blob/main/pi_to_firebase.py
# and https://github.com/AMHD/Connecting-Raspberry-Pi-with-Firebase-Database/blob/master/README.md
# with instructions from https://www.hackster.io/ahmedibrrahim/iot-using-raspberry-pi-and-firebase-and-android-dbe61d#toc-code-explanation-25
# version 2.0
import time
import firebase_admin
from picamera2 import Picamera2
from firebase_admin import credentials, storage
from picamera2.encoders import H264Encoder
from picamera2.outputs import PyavOutput

cred = credentials.Certificate('/home/anandita/dev/IoT_birdfeeder/bird-not-squirrel-e279b-firebase-adminsdk-fbsvc-e2bc00fbba.json')
firebase_admin.initialize_app(cred, {
    'storageBucket': 'bird-not-squirrel-e279b.firebasestorage.app'
});

camera = Picamera2(); 
name = "intruder.mp4";

def video_capture(): 
    video_config = camera.create_video_configuration(
        main={"size": (480, 480), 'format': 'YUV420'}
    )
    camera.configure(video_config)
    encoder = H264Encoder(10000000)  # bitrate
    output = PyavOutput(name)
    
    camera.start_recording(encoder, output)
    time.sleep(10);
    camera.stop_recording();

def upload_blob():

    bucket = storage.bucket()
    blob = bucket.blob(name)
    blob.upload_from_filename(name)

    print(
        f"File {name} uploaded."
    )



# if statement for if yolo finds a character that is not a bird 
try: 
    video_capture();
    upload_blob();
except: 
    camera.close();
