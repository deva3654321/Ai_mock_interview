from flask import Flask, render_template, request, jsonify, session
import os
import threading
import requests
import re

app = Flask(__name__)
app.secret_key = os.urandom(24)
app.config['SESSION_PERMANENT'] = True

# Global memory cache to hold background calculation states safely across worker instances
EVAL_CACHE = {}

# ⚡ ACTIVE INFRASTRUCTURE INFRA-KEY
GROQ_API_KEY = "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" 

QUESTIONS = [
    "Tell me about yourself.",
    "What projects have you worked on?",
    "What is Python?",
    "What is Object Oriented Programming?",
    "Explain Flask.",
    "What are APIs?",
    "What is SQL?"
]

def call_groq_api(prompt_content):
    """Helper function to execute cloud inference requests with relaxed timeouts."""
    if not GROQ_API_KEY or "YOUR_GROQ" in GROQ_API_KEY:
        return "Error: Please configure a valid cloud API key."
        
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "llama-3.1-8b-instant", 
        "messages": [{"role": "user", "content": prompt_content}],
        "temperature": 0.2
    }
    
    try:
        # 15-second timeout prevents sudden ReadTimeout exceptions under heavy server loads
        response = requests.post(url, json=payload, headers=headers, timeout=15)
        if response.status_code == 200:
            return response.json()['choices'][0]['message']['content'].strip()
        return f"Error Code: {response.status_code}"
    except requests.exceptions.Timeout:
        return "Pipeline Timeout: The cloud engine took too long to compile feedback. Please submit again."
    except Exception as e:
        return f"Pipeline Failure: {str(e)}"

def async_evaluate(session_id, question, answer, current_scores_list):
    """Runs evaluation cloud query and extracts numerical grades."""
    eval_prompt = f"""
    You are an expert technical interviewer evaluating a candidate's answer.
    
    Question Asked: "{question}"
    Candidate's Answer: "{answer}"
    
    Evaluate the response carefully. You MUST strictly follow this exact 3-line format layout:
    
    Score: X/10
    Result: PASS
    Feedback: [Your brief constructive feedback sentence here]
    
    Rules:
    1. X must be a single numerical digit from 1 to 10. The score line MUST read as "Score: X/10" explicitly.
    2. Result must be either PASS or FAIL in capital letters.
    3. Keep the feedback line limited to a single concise sentence.
    """
    feedback = call_groq_api(eval_prompt)
    
    try:
        match = re.search(r"Score:\s*(\d+)\s*/10", feedback, re.IGNORECASE)
        if match:
            score_val = int(match.group(1))
            current_scores_list.append(score_val)
    except Exception as e:
        print("Regex Parsing Error:", e)

    EVAL_CACHE[session_id] = {
        "feedback": feedback,
        "updated_scores": current_scores_list
    }

def async_generate_project_question(session_id, asked_q, answer):
    """Generates a contextual project follow-up question."""
    followup_prompt = f"The candidate was asked: '{asked_q}'. They answered: '{answer}'. Generate ONE short, sharp technical follow-up interview question about their project. Return ONLY the raw question text without markdown wrappers."
    EVAL_CACHE[f"{session_id}_next_q"] = call_groq_api(followup_prompt)

@app.route('/')
def home():
    """Renders the Lobby page (Greetings & Rules)"""
    return render_template('index.html')

@app.route('/interview')
def interview_room():
    """Renders the core interview interactive workspace"""
    return render_template('interview.html')

@app.route('/start_interview')
def start_interview():
    if 'user_token' not in session:
        session['user_token'] = os.urandom(8).hex()
    
    session['current_question_idx'] = 0
    session['project_followup_count'] = 0
    session['project_followup_pending'] = False
    session['active_question_str'] = QUESTIONS[0]
    session['scores'] = [] 
    session.modified = True

    return jsonify({
        "question": f"Hello! Welcome to your AI Mock Interview. Let's begin. {QUESTIONS[0]}"
    })

@app.route('/transcribe_audio', methods=['POST'])
def transcribe_audio():
    """Receives binary audio streams and parses transcription payloads safely via Groq Whisper."""
    if 'audio_file' not in request.files:
        return jsonify({"error": "No audio file provided"}), 400
        
    audio_file = request.files['audio_file']
    filename = audio_file.filename
    
    # Clean extensions map matching incoming multi-part data stream signatures
    if filename.endswith('.mp4') or 'mp4' in audio_file.mimetype:
        ext = 'mp4'
        mimetype = 'audio/mp4'
    else:
        ext = 'webm'
        mimetype = 'audio/webm'
        
    audio_bytes = audio_file.read()
    if len(audio_bytes) == 0:
        return jsonify({"error": "Received empty audio file data from browser buffer."}), 400
        
    url = "https://api.groq.com/openai/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    
    # 🌟 CORRECT TUPLE DESIGNATION: Resolves 'Remote end closed connection' network crashes
    files = {
        "file": (f"recording.{ext}", audio_bytes, mimetype),
        "model": (None, "whisper-large-v3"), # Correct, active cloud audio model key
        "language": (None, "en"),
        "temperature": (None, "0.0") # 0.0 temperature enforces absolute technical precision
    }
    
    try:
        response = requests.post(url, headers=headers, files=files, timeout=15)
        if response.status_code == 200:
            return jsonify({"transcript": response.json().get("text", "").strip()})
        return jsonify({"error": f"Groq Media Reject Code {response.status_code}: {response.text}"}), 500
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "DNS Name Resolution Failure. Check your system connection parameters to api.groq.com."}), 503
    except Exception as e:
        return jsonify({"error": f"Transcription engine failure: {str(e)}"}), 500

@app.route('/submit_answer', methods=['POST'])
def submit_answer():
    if 'current_question_idx' not in session:
        return jsonify({"next_question": "Interview Stopped", "status": "expired"})

    try:
        data = request.get_json() or {}
        answer = data.get("answer", "").strip()
        user_token = session['user_token']
        idx = session['current_question_idx']
        
        if idx >= len(QUESTIONS):
            return jsonify({"next_question": "Interview Completed.", "status": "done"})

        asked_q = session.get('active_question_str', QUESTIONS[idx])
        is_project_base_q = "projects have you worked on" in QUESTIONS[idx].lower()

        # CLARIFICATION / CONFUSION PATTERNS INTERCEPTOR
        confusion_patterns = [
            r"don'?t\s+understand", r"not\s+understand", r"explain\s+(the\s+)?question", 
            r"what\s+(does\s+that|do\s+you)\s+mean", r"too\s+hard", r"repeat\s+or\s+simplify",
            r"clarify", r"i'm\s+confused"
        ]
        
        if any(re.search(pattern, answer.lower()) for pattern in confusion_patterns):
            simplify_prompt = f"""
            The candidate did not understand this technical interview question: "{asked_q}"
            Rephrase and explain this question in extremely simple, friendly, beginner-friendly english.
            Keep your response to 2 sentences max, and end it by explicitly asking them to try answering again.
            """
            simplified_explanation = call_groq_api(simplify_prompt)
            session['active_question_str'] = asked_q  
            return jsonify({
                "next_question": simplified_explanation, 
                "status": "processing",
                "is_explanation": True  
            })

        EVAL_CACHE.pop(user_token, None)
        current_scores = list(session.get('scores', []))
        threading.Thread(target=async_evaluate, args=(user_token, asked_q, answer, current_scores)).start()

        if is_project_base_q or session.get('project_followup_pending'):
            if is_project_base_q and not session.get('project_followup_pending'):
                session['project_followup_pending'] = True
                session['project_followup_count'] = 1
            else:
                session['project_followup_count'] += 1

            if session['project_followup_count'] > 3:
                session['project_followup_pending'] = False
                session['current_question_idx'] += 1
                next_q = QUESTIONS[session['current_question_idx']] if session['current_question_idx'] < len(QUESTIONS) else "Interview Completed."
                session['active_question_str'] = next_q
                session.modified = True
                return jsonify({"next_question": next_q, "status": "processing"})

            EVAL_CACHE.pop(f"{user_token}_next_q", None)
            threading.Thread(target=async_generate_project_question, args=(user_token, asked_q, answer)).start()
            
            session.modified = True
            return jsonify({"next_question": "GENERATING_ASYNC_PROJECT_Q", "status": "processing"})

        session['current_question_idx'] += 1
        next_q = QUESTIONS[session['current_question_idx']] if session['current_question_idx'] < len(QUESTIONS) else "Interview Completed."
        
        session['active_question_str'] = next_q
        session.modified = True
        return jsonify({"next_question": next_q, "status": "processing"})

    except Exception as e:
        return jsonify({"next_question": "Interview Interrupted", "status": "error"})

@app.route('/get_async_update')
def get_async_update():
    user_token = session.get('user_token', '')
    cached_data = EVAL_CACHE.get(user_token, None)
    
    feedback = None
    if cached_data and isinstance(cached_data, dict):
        feedback = cached_data.get("feedback")
        session['scores'] = cached_data.get("updated_scores", [])
        session.modified = True
        EVAL_CACHE.pop(user_token, None)

    next_q = EVAL_CACHE.pop(f"{user_token}_next_q", None)
    return jsonify({
        "feedback": feedback,
        "next_question": next_q
    })

@app.route('/get_final_summary')
def get_final_summary():
    scores = session.get('scores', [])
    if not scores:
        return jsonify({"final_output": "<h3>Final Result</h3><p>No operational logs found.</p>"})
    
    avg_score = sum(scores) / len(scores)
    overall_status = "PASS" if avg_score >= 6.0 else "FAIL"
    color_status = "green" if overall_status == "PASS" else "red"
    
    html_summary = f"""
    <hr style="border: 1px solid #ccc; margin: 20px 0;">
    <div style="padding: 15px; border-radius: 8px; background-color: #f9f9f9; color: #333; text-align: left; border-left: 5px solid {color_status};">
        <h2 style="margin-top: 0;">Final Result Summary</h2>
        <p><strong>Total Metrics Logged:</strong> {len(scores)}</p>
        <p><strong>Cumulative Average Rating:</strong> {avg_score:.1f}/10</p>
        <p><strong>Overall Status:</strong> <span style="color: {color_status}; font-weight: bold;">{overall_status}</span></p>
    </div>
    """
    return jsonify({"final_output": html_summary})

if __name__ == '__main__':
    app.run(debug=True)