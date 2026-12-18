let mediaRecorder = null;
let audioChunks = [];
let isRecording = false;
let pollInterval = null;

// Hybrid streaming preview variables
let liveRecognition = null;
let finalTranscriptPlaceholder = "";

console.log("High-Speed Voice Pipeline: Active (Hybrid Real-Time Mode).");

function startInterview() {
    fetch('/start_interview')
        .then(response => response.json())
        .then(data => {
            document.getElementById("question").innerText = data.question;
            document.getElementById("result").innerText = "Systems initialized. Click the mic button, speak, and click it again when finished.";
            document.getElementById("answer").value = "";
            speak(data.question);
        });
}

function toggleRecording() {
    if (!isRecording) {
        startRecording();
    } else {
        stopRecordingAndProcess();
    }
}

function startRecording() {
    window.speechSynthesis.cancel(); 
    audioChunks = [];
    finalTranscriptPlaceholder = "";
    document.getElementById("answer").value = "";

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        alert("Your browser blocks microphone access or does not support recording.");
        return;
    }

    // Explicit codec definitions mapped to prevent Groq API invalid request errors
    let options = { mimeType: 'audio/webm;codecs=opus' };
    if (!MediaRecorder.isTypeSupported('audio/webm;codecs=opus')) {
        if (MediaRecorder.isTypeSupported('audio/webm')) {
            options = { mimeType: 'audio/webm' };
        } else if (MediaRecorder.isTypeSupported('audio/mp4')) {
            options = { mimeType: 'audio/mp4' }; 
        } else {
            options = { mimeType: '' }; 
        }
    }

    // ⚡ STREAMING PREVIEW ENGINE LOGIC
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
        liveRecognition = new SpeechRecognition();
        liveRecognition.lang = "en-IN";
        liveRecognition.continuous = true;
        liveRecognition.interimResults = true;

        liveRecognition.onresult = function(event) {
            let interimTranscript = "";
            let currentFinal = "";
            
            for (let i = event.resultIndex; i < event.results.length; ++i) {
                if (event.results[i].isFinal) {
                    currentFinal += event.results[i][0].transcript + " ";
                } else {
                    interimTranscript += event.results[i][0].transcript;
                }
            }
            
            document.getElementById("answer").value = (finalTranscriptPlaceholder + currentFinal + interimTranscript).trim();
            if (currentFinal) {
                finalTranscriptPlaceholder += currentFinal;
            }
        };
        liveRecognition.start();
    }

    navigator.mediaDevices.getUserMedia({ audio: true })
        .then(stream => {
            mediaRecorder = new MediaRecorder(stream, options);
            mediaRecorder.ondataavailable = event => {
                if (event.data.size > 0) {
                    audioChunks.push(event.data);
                }
            };

            mediaRecorder.onstop = () => {
                const audioBlob = new Blob(audioChunks, { type: options.mimeType });
                sendAudioToWhisper(audioBlob, options.mimeType);
            };

            mediaRecorder.start();
            isRecording = true;
            
            document.getElementById("mic-btn").innerText = "■ Stop Recording";
            document.getElementById("mic-btn").style.backgroundColor = "#dc3545"; 
            document.getElementById("result").innerText = "🎤 LISTENING LIVE... Words register immediately. Press again to finish.";
        })
        .catch(err => {
            console.error("Mic Access Error: ", err);
            if(liveRecognition) liveRecognition.stop();
            alert("Could not access microphone. Please check browser permissions.");
            document.getElementById("result").innerText = "Mic access blocked.";
        });
}

function stopRecordingAndProcess() {
    if (liveRecognition) {
        liveRecognition.stop();
    }

    if (mediaRecorder && isRecording) {
        mediaRecorder.stop();
        isRecording = false;
        
        document.getElementById("mic-btn").innerText = "🎤 Start Recording";
        document.getElementById("mic-btn").style.backgroundColor = "#007bff"; 
        document.getElementById("result").innerText = "⚡ Polishing text format structure via Groq Whisper Engine...";
        
        mediaRecorder.stream.getTracks().forEach(track => track.stop());
    }
}

function sendAudioToWhisper(audioBlob, mimeType) {
    const formData = new FormData();
    const ext = mimeType.includes('mp4') ? 'mp4' : 'webm';
    formData.append('audio_file', audioBlob, `interview_voice.${ext}`);

    fetch('/transcribe_audio', {
        method: 'POST',
        body: formData
    })
    .then(response => response.json())
    .then(data => {
        if (data.transcript) {
            document.getElementById("answer").value = data.transcript;
            document.getElementById("result").innerText = "✅ Transcribed successfully! Review your answer text, then press Submit.";
        } else {
            document.getElementById("result").innerText = "Error: " + (data.error || "Could not parse audio.");
        }
    })
    .catch(error => {
        console.error(error);
        document.getElementById("result").innerText = "Server communication failure.";
    });
}

function submitAnswer() {
    clearInterval(pollInterval);
    const answer = document.getElementById("answer").value.trim();
    if (answer === "") {
        alert("Please say something or type an answer first.");
        return;
    }

    document.getElementById("answer").value = "";
    document.getElementById("result").innerText = "🤖 Checking response details...";

    fetch('/submit_answer', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answer: answer })
    })
    .then(response => response.json())
    .then(data => {
        if (data.next_question === "Interview Completed.") {
            document.getElementById("question").innerText = "Interview Wrap-up Operations Enforced.";
            speak("The interview is complete. Fetching your final results now.");
            pollInterval = setInterval(() => pollForUpdates(true), 400);
        } else if (data.is_explanation) {
            document.getElementById("question").innerText = data.next_question;
            document.getElementById("result").innerText = "💡 Concept simplified above! Record your answer when ready.";
            speak(data.next_question);
        } else if (data.next_question !== "GENERATING_ASYNC_PROJECT_Q") {
            document.getElementById("question").innerText = data.next_question;
            speak(data.next_question);
            pollInterval = setInterval(() => pollForUpdates(false), 400);
        } else {
            document.getElementById("question").innerText = "Thinking of the next follow-up question...";
            pollInterval = setInterval(() => pollForUpdates(false), 400);
        }
    })
    .catch(error => {
        console.error(error);
        document.getElementById("result").innerText = "Network failure.";
    });
}

function pollForUpdates(isFinalTurn = false) {
    fetch('/get_async_update')
        .then(response => response.json())
        .then(data => {
            if (data.feedback) {
                document.getElementById("result").innerText = data.feedback;
                if (isFinalTurn) {
                    clearInterval(pollInterval);
                    fetchFinalSummaryCard();
                }
            }
            if (data.next_question) {
                document.getElementById("question").innerText = data.next_question;
                speak(data.next_question);
                clearInterval(pollInterval);
            }
            if (!isFinalTurn && data.feedback && document.getElementById("question").innerText !== "Thinking of the next follow-up question...") {
                clearInterval(pollInterval);
            }
        });
}

function fetchFinalSummaryCard() {
    fetch('/get_final_summary')
        .then(response => response.json())
        .then(data => {
            const resultDiv = document.getElementById("result");
            resultDiv.innerHTML = resultDiv.innerHTML + data.final_output;
        });
}

function speak(text) {
    window.speechSynthesis.cancel(); 
    const sanitizedText = text.replace(/[*#`{}️🤖🎤|]/g, '').trim();
    let speech = new SpeechSynthesisUtterance(sanitizedText);
    speech.lang = "en-IN";
    speech.rate = 1.0;
    window.speechSynthesis.speak(speech);
}