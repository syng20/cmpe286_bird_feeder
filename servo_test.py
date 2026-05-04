# taken from https://www.learnrobotics.org/blog/raspberry-pi-servo-motor/
# version 1.2

import RPi.GPIO as GPIO
from time import sleep

## add your servo BOARD PIN number ##
servo_pin = 16

GPIO.setmode(GPIO.BOARD)
GPIO.setup(servo_pin, GPIO.OUT)

pwm=GPIO.PWM(servo_pin, 50)
pwm.start(0)

## edit these duty cycle % values ##
left = 0
# neutral = 10 # - no need to stop at middle
right = 12
#### that's all folks ####



print("begin test")

while (1):
	print("duty cycle", left,"% at left -90 deg")
	pwm.ChangeDutyCycle(2.5)
	sleep(1)

	# print("duty cycle", neutral,"% at 0 deg")
	# pwm.ChangeDutyCycle(neutral)
	# sleep(1)

	print("duty cycle",right, "% at right +90 deg")
	pwm.ChangeDutyCycle(right)
	sleep(1)

print("end of test")

pwm.stop()
GPIO.cleanup()
