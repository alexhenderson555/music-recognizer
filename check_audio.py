import pyaudiowpatch as pa

p = pa.PyAudio()

print("=" * 60)
print("Available audio devices:")
print("=" * 60)

for i in range(p.get_device_count()):
    try:
        info = p.get_device_info_by_index(i)
        is_loop = info.get('isLoopbackDevice', False)
        inputs = info.get('maxInputChannels', 0)
        name = info.get('name', 'Unknown')
        
        marker = " <-- LOOPBACK" if is_loop else ""
        print(f"[{i}] {name}")
        print(f"     inputs={inputs}, loopback={is_loop}{marker}")
    except Exception as e:
        print(f"[{i}] Error: {e}")

print("=" * 60)

try:
    default = p.get_default_wasapi_loopback()
    if default:
        print(f"Default loopback: {default['name']}")
        print(f"  Index: {default['index']}")
        print(f"  Channels: {default['maxInputChannels']}")
        print(f"  Sample rate: {default['defaultSampleRate']}")
except Exception as e:
    print(f"get_default_wasapi_loopback error: {e}")

p.terminate()
