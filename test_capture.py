import pyaudiowpatch as pa
import numpy as np
import time

p = pa.PyAudio()

# Получаем loopback устройство
device = p.get_default_wasapi_loopback()
print(f"Using: {device['name']}")
print(f"Index: {device['index']}, Channels: {device['maxInputChannels']}, Rate: {device['defaultSampleRate']}")

device_index = int(device['index'])
channels = int(device['maxInputChannels'])
rate = int(device['defaultSampleRate'])
chunk = 1024

print("\nCapturing 3 seconds of audio...")
print("Make sure music is playing!")

try:
    stream = p.open(
        format=pa.paInt16,
        channels=channels,
        rate=rate,
        input=True,
        input_device_index=device_index,
        frames_per_buffer=chunk
    )
    
    frames = []
    for i in range(int(rate * 3 / chunk)):
        data = stream.read(chunk, exception_on_overflow=False)
        frames.append(data)
    
    stream.stop_stream()
    stream.close()
    
    # Анализируем
    audio = np.frombuffer(b''.join(frames), dtype=np.int16).astype(np.float32)
    audio = audio / 32768.0
    
    level = np.abs(audio).mean()
    max_level = np.abs(audio).max()
    
    print(f"\nResults:")
    print(f"  Samples captured: {len(audio)}")
    print(f"  Average level: {level:.4f}")
    print(f"  Max level: {max_level:.4f}")
    
    if level < 0.001:
        print("\n[WARNING] Audio level is very low - maybe no sound playing?")
    else:
        print("\n[OK] Audio captured successfully!")
        
except Exception as e:
    print(f"\n[ERROR] {e}")
    import traceback
    traceback.print_exc()

p.terminate()
