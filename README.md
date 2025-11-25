<div align="center">

# 🩺 CareWave  
Voice-first, LLM-powered medical scheduling

</div>

## ✨ Overview
CareWave turns appointment booking into a natural conversation. Patients talk (or type), the assistant understands intent, validates real availability, books/cancels/reschedules, and speaks back the results. Front-desk teams get a live dashboard, manual override form, Cal.com fallback widget, and automated reminders.

## 🎯 Core Capabilities
- **Conversational + Voice agent** – record audio in-browser, auto-transcribe, route through Groq (`llama-3.1-8b-instant`), and reply with gTTS speech.
- **Multi-agent orchestration** – User, Doctor, Scheduler bots coordinate via LangGraph to capture intent, match specialties, and confirm slots.
- **Smart scheduling rules** – validates time zones, doctor working days/hours, conflict resolution, and alternative slot suggestions.
- **Inline Cal.com widget** – embed any Cal.com URL so traditional self-schedulers stay in sync.
- **Email notifications** – confirmations, reminders, cancellations (SMTP creds optional but supported).
- **Admin toolkit** – manual booking form, appointment list with cancel controls, debug panel, session reset.

## 🧱 Architecture
| Layer | Tech |
| --- | --- |
| UI | Streamlit + custom audio recorder & player |
| Conversational brain | LangChain, LangGraph, Groq Chat (llama-3.1-8b-instant) |
| Voice I/O | SpeechRecognition (Google STT), gTTS |
| Scheduling logic | Python services + Streamlit session state |
| Notifications | SMTP (Gmail/any provider) |

## 🚀 Quick Start
```bash
git clone <your-new-repo-url>.git carewave
cd carewave
pip install -r requirements.txt

# copy env template and add your keys
cp .env.example .env
# set GROQ_API_KEY and (optional) SMTP + CAL_COM_URL

streamlit run app.py
```

### Required `.env` vars
```
GROQ_API_KEY=your_groq_key
CAL_COM_URL=https://cal.com/your-org/your-event   # optional but recommended
SMTP_USERNAME=...  # optional
SMTP_PASSWORD=...
SENDER_EMAIL=...
```

## 🗺️ App Walkthrough
1. **Chat panel** – type or click the mic. Transcripts show in the chat, and the assistant speaks back every response.
2. **Voice recorder** – powered by `st_audiorec`; includes STT confidence checks. Low-confidence audio triggers polite re-asks instead of bad bookings.
3. **Current Appointments** – live list sorted by time with cancel buttons and email capture prompts.
4. **Cal.com embed** – iframe below the appointment list for users who prefer a traditional calendar view.
5. **Manual Booking form** – staff-only quick add for walk-ins or phone calls.
6. **Debug expander** – inspect session state, clear data, verify environment changes.

## 🧠 Multi-Agent Flow
1. **User Bot**: greets, collects basic info, detects booking vs. info requests.  
2. **Doctor Bot**: reads recent context, recommends specialties, and reasons about symptoms.  
3. **Scheduler Bot**: calls scheduling helpers, evaluates conflicts, triggers tool calls, or fetches fallback copy.  
4. **Coordinator Nodes**: detect conflicts, run priority manager, and finalize conversation state.  
5. **LLM fallback**: every unmatched query is answered by Groq with guardrails (medical advice deflection, clarification prompts, off-topic handling).

## 🔧 Development Notes
- **Models** – update `settings.yaml` to switch Groq models. Defaults to `llama-3.1-8b-instant`.
- **Tools** – scheduling helpers are plain Python functions; LangChain `StructuredTool`s are exported separately for agents.
- **Voice** – pygame dependency removed; gTTS + Streamlit audio player handle playback cross-platform.
- **Cal.com** – change `CAL_COM_URL` anytime; the iframe automatically adjusts height.

## ✅ Roadmap Ideas
- Google/Microsoft calendar sync via Cal.com or Nylas
- SMS/WhatsApp reminders via Twilio
- Intake form integration (Typeform/Fillout)
- Provider portal with authentication + roster management
- Analytics dashboard (Metabase/Retool) for volume, no-shows, conversion

## 🤝 Contributing
1. Fork the repo  
2. Create a feature branch  
3. Run lint/tests locally  
4. Open a PR describing the change & screenshots/gifs if UI-related

## 📄 License & Support
- Apache 2.0 – see `LICENSE`
- Issues & feature requests via GitHub
- Direct support: hsuswiowkskow@gmail.com

<div align="center">

Built with ❤️ to make medical scheduling effortless.

</div>