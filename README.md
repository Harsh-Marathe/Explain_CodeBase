# Explain This Codebase

An interactive developer tool that parses any public GitHub repository, constructs its file tree, and outputs plain-English explanations of what each major code file or module does. It uses advanced LLM summarization (Claude/OpenAI) when configured, and falls back to structural offline static analysis when no API keys are present.

To ensure a smooth, high-fidelity experience, the tool streams analysis progress in real time using **Server-Sent Events (SSE)**.

---

## Why I Built This

Every time I join a new project, start an internship, or try to contribute to open source, I face the same roadblock: opening an unfamiliar codebase and spending hours or days trying to construct a mental model of how all the components fit together. Documentation is frequently outdated, missing, or structured for APIs rather than codebase architecture.

I built **Explain This Codebase** to solve my own problem. I wanted a fast, lightweight dashboard where I could paste a repository link, see the directory structure instantly, and click on any file to get a concise 2-3 sentence explanation of its responsibility. By implementing a dual-mode engine (LLM and Offline Static Analysis), the tool is fast, resilient to API downtime, and accessible even without active API credits.

---

## Features

- **Collapsible File Tree**: Interactive left-pane directory tree sorted folders-first, then files, matching modern editor behavior.
- **Real-Time Progress Streaming**: Uses Server-Sent Events (SSE) to update the frontend as cloning, indexing, and summaries occur (e.g., "Analyzing main.py (14/30)...").
- **Real-time Terminal Logger**: Interactive scrolling logs showing detailed background task updates.
- **Dual Summarization Engine**:
  - **LLM Mode**: Calls Claude (`claude-3-5-sonnet`) or OpenAI (`gpt-4o-mini`) to write plain-English summaries.
  - **Offline Static Analysis**: Reads local files and extracts docstrings, imported modules, class definitions, and function names using AST parsing (Python) and regex matching (JS/TS) to build structure summaries without API dependencies.
- **Caching Layer**: Results are cached in-memory keyed by repo URL and git commit hash to prevent redundant clone operations and costly LLM requests.
- **Auto-guard Caps**: Limits scans to a maximum of 100 code files to prevent rate-limiting on large repositories.
- **Premium Glassmorphic UI**: Translucent styling with custom purple-indigo glows and smooth hover animations.

---

## File Structure

```
├── backend/
│   ├── main.py          # FastAPI application, background tasks, and SSE routes
│   ├── utils.py         # Git clone handlers, ignore matching, AST, & LLM wrappers
│   ├── requirements.txt # Python dependencies
│   └── .env.example     # Environment template
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   └── FileTree.jsx # Collapsible recursive directory tree
│   │   ├── App.jsx          # Dashboard layout, SSE handlers, panel rendering
│   │   ├── index.css        # Glassmorphic custom CSS and layout styles
│   │   └── main.jsx         # React application entrypoint
│   ├── package.json
│   └── vite.config.js
│
├── README.md            # You are here
└── PROJECT_EXPLANATION.txt # Interview prep details
```

---

## Installation & Local Setup

### Prerequisite
Ensure you have `git`, `python 3.9+`, and `node` installed on your machine.

### 1. Setup Backend
1. Open a terminal and navigate to the backend folder:
   ```bash
   cd backend
   ```
2. Create a virtual environment:
   ```bash
   python -m venv venv
   # Activate it:
   # On Windows:
   venv\Scripts\activate
   # On MacOS/Linux:
   source venv/bin/activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Create a `.env` file from the example:
   ```bash
   cp .env.example .env
   ```
5. Add your API keys (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`) to the `.env` if you want LLM summaries. If left blank, the app will run in offline mode.
6. Launch the server:
   ```bash
   python main.py
   ```
   The backend will run on `http://127.0.0.1:8000`.

### 2. Setup Frontend
1. Open a new terminal and navigate to the frontend folder:
   ```bash
   cd frontend
   ```
2. Install dependencies:
   ```bash
   npm install
   ```
3. Start the Vite development server:
   ```bash
   npm run dev
   ```
4. Open your browser to `http://localhost:5173`.

---

## Deployment Notes

### 1. Backend (Render / Railway)
- **Deployment Source**: Connect your repository and select the `/backend` folder as the root directory.
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Environment Variables**: Add `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` if using LLMs.

### 2. Frontend (Vercel / Netlify)
- **Build Command**: `npm run build`
- **Output Directory**: `dist`
- **Environment Variables**: Set `VITE_API_BASE_URL` to your backend's deployed URL (e.g. `https://your-backend.onrender.com`).
