# using code from https://github.com/firebase/functions-samples/blob/49d729f60d87e736c590b407ddf43110a47b95cb/Python/thumbnails/functions/main.py#L35-L73
# and https://github.com/firebase/functions-samples/blob/main/Python/fcm-notifications/functions/main.py
# version 2.3


import io
import pathlib

from firebase_admin import initialize_app, messaging, firestore
initialize_app()
from firebase_functions import storage_fn

@storage_fn.on_object_finalized(bucket="bird-not-squirrel-e279b.firebasestorage.app", region="us-west1") 
def detect_object_uploaded(event: storage_fn.CloudEvent[storage_fn.StorageObjectData]): 
    db = firestore.client()
    obj_name = event.data.name

    tokens_ref = db.collection("fcmTokens").stream()
    registration_tokens = []
    for doc in tokens_ref:
        print(f"{doc.id} => {doc.to_dict()}")
        token_data = doc.to_dict().get("token")
        if token_data:
            registration_tokens.append(token_data)
    if not registration_tokens:
        print("There are no tokens to send notifications to.")
        return
    
    notif_title = "Default Message"
    notif_body = "A file has been placed in the storage."

    if (obj_name == "intruder.mp4"): 
        notif_title = "Creature Detected"
        notif_body = "A creature has been detected near your birdfeeder."
    if (obj_name == "bird.mp4"): 
        notif_title = "Bird Detected"
        notif_body = "A bird has been detected near your birdfeeder."

    message = messaging.MulticastMessage(
        notification=messaging.Notification(
        title=notif_title,
        body=notif_body,
        ), 
        android=messaging.AndroidConfig(
            priority='high',
        ),
        tokens=registration_tokens,
    )

    try:
        response = messaging.send_each_for_multicast(message)
        print(f"Successfully sent {response.success_count} messages.")
        if response.failure_count > 0:
            print(f"Failed to send to {response.failure_count} devices.")
    except Exception as e:
        print(f"Error triggering multicast: {e}")

