use std::process::{Command, Stdio};
use std::fs;

fn main() {
    loop {
        println!("Xarvis> ");
        let mut input = String::new();
        std::io::stdin().read_line(&mut input).unwrap();
        let input = input.trim();

        let mut input = input.to_string();
        let mut voice_seconds: Option<u64> = None;
        if input.to_lowercase().starts_with("voice") {
            let parts: Vec<&str> = input.split_whitespace().collect();
            if parts.len() > 1 {
                if let Ok(sec) = parts[1].parse::<u64>() {
                    voice_seconds = Some(sec);
                }
            }
            input = "__voice__".to_string();
        }

        if input.eq_ignore_ascii_case("exit") {
            break;
        }

        let mut child = Command::new("/Users/optimus/Projects/xarvis/engine/venv/bin/python3")
            .arg("/Users/optimus/Projects/xarvis/engine/model_client.py")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped()) 
            .spawn()
            .expect("Failed to start Python engine");

        {
            let stdin = child.stdin.as_mut().expect("Failed to open stdin");
            let mut payload_map = serde_json::Map::new();
            payload_map.insert("query".to_string(), serde_json::Value::String(input));
            if let Some(sec) = voice_seconds {
                payload_map.insert("voice_seconds".to_string(), serde_json::Value::Number(sec.into()));
            }
            let payload = serde_json::Value::Object(payload_map);
            serde_json::to_writer(stdin, &payload).expect("Failed to write JSON to stdin");
        }

        let output = child.wait_with_output().expect("Failed to read stdout");

        let stderr_str = String::from_utf8_lossy(&output.stderr);
        if !stderr_str.trim().is_empty() {
            eprintln!("Python STDERR:\n{}", stderr_str);
        }

        let stdout_str = String::from_utf8_lossy(&output.stdout);
        let response: serde_json::Value = match serde_json::from_str(&stdout_str) {
            Ok(val) => val,
            Err(err) => {
                eprintln!("Failed to parse JSON from Python output: {}", err);
                eprintln!("Python STDOUT was:\n{}", stdout_str);
                continue; 
            }
        };

        if let Some(text) = response["response_text"].as_str() {
            println!("Xarvis: {}", text);
        } else {
            println!("Xarvis: {}", response["response_text"]);
        }

        if let Some(cmd) = response["command"].as_str() {
            println!("Executing: {}", cmd);
            let _ = Command::new("sh")
                .arg("-c")
                .arg(cmd)
                .status();
        }

        if let Some(audio) = response["audio_path"].as_str() {
            if fs::metadata(audio).is_ok() {
                let _ = Command::new("afplay")
                    .arg(audio)
                    .status(); 
            }
        }
    }
}
