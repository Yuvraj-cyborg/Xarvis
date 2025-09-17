import subprocess
import uuid

def synthesize_voice(text):
    output_path = f"./out_{uuid.uuid4().hex}.aiff"
    subprocess.run(["say", text, "-o", output_path])
    return output_path
