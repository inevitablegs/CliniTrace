# Downloads the NLI verifier model (Apache-2.0) used by verifier check 3 (~285 MB).
$dir = "models/nli-deberta-v3-xsmall"
New-Item -ItemType Directory -Force $dir | Out-Null
$base = "https://huggingface.co/Xenova/nli-deberta-v3-xsmall/resolve/main"
Invoke-WebRequest "$base/config.json" -OutFile "$dir/config.json"
Invoke-WebRequest "$base/tokenizer.json" -OutFile "$dir/tokenizer.json"
Invoke-WebRequest "$base/onnx/model.onnx" -OutFile "$dir/model.onnx"
Write-Host "NLI model ready in $dir"
