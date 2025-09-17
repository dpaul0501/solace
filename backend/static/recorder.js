let mediaRecorder, chunks = [];
async function startRec() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  mediaRecorder = new MediaRecorder(stream, { mimeType: "audio/webm" });
  chunks = [];
  mediaRecorder.ondataavailable = e => { if (e.data.size > 0) chunks.push(e.data); };
  mediaRecorder.onstop = async () => {
    const blob = new Blob(chunks, { type: "audio/webm" });
    document.dispatchEvent(new CustomEvent("audio_blob_ready", { detail: blob }));
  };
  mediaRecorder.start();
}
function stopRec() { if (mediaRecorder && mediaRecorder.state !== "inactive") mediaRecorder.stop(); }
