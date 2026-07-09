import os
import uuid
import shutil
import stat
import asyncio
import logging
import subprocess
from fastapi import FastAPI, BackgroundTasks, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv
import json

from utils import (
    parse_github_url,
    should_analyze_file,
    generate_static_summary,
    generate_llm_summary,
    build_tree,
    IGNORED_DIRS
)

# Initialize configuration
load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("explain-codebase")

app = FastAPI(title="Explain This Codebase API")

# CORS setup for development and deployment
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory storage
# CACHE maps (repo_url, commit_hash) -> result_dict
CACHE = {}
# TASKS maps task_id -> task_status_dict
TASKS = {}
# QUEUES maps task_id -> asyncio.Queue for SSE events
QUEUES = {}

# Temp directory path inside the workspace
BASE_TEMP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "temp_repos")

class AnalyzeRequest(BaseModel):
    repo_url: str

def remove_readonly(func, path, excinfo):
    """
    Error handler for shutil.rmtree on Windows when files are read-only.
    """
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception as e:
        logger.error(f"Failed to delete {path} in onerror handler: {str(e)}")

def get_git_commit_hash(repo_path: str) -> str:
    """
    Gets the HEAD commit hash of the cloned repository.
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout.strip()
    except Exception as e:
        logger.error(f"Failed to get commit hash: {str(e)}")
        return "unknown_commit"

def analyze_repo_worker(task_id: str, repo_url: str, loop: asyncio.AbstractEventLoop):
    """
    Synchronous worker running in a thread pool. It handles cloning,
    walking, analyzing, and updates progress to the queue using loop.call_soon_threadsafe.
    """
    def send_event(event_data: dict):
        if task_id in QUEUES:
            loop.call_soon_threadsafe(QUEUES[task_id].put_nowait, event_data)

    owner = ""
    repo = ""
    try:
        owner, repo = parse_github_url(repo_url)
    except Exception as e:
        send_event({
            "status": "failed",
            "error": f"Invalid URL format: {str(e)}"
        })
        return

    # Prepare temp directory
    os.makedirs(BASE_TEMP_DIR, exist_ok=True)
    temp_dir = os.path.join(BASE_TEMP_DIR, f"repo_{task_id}")

    try:
        # 1. Clone Repo
        send_event({
            "status": "cloning",
            "message": f"Cloning public repository {owner}/{repo}..."
        })
        
        # Clone with depth 1
        clone_cmd = ["git", "clone", "--depth", "1", f"https://github.com/{owner}/{repo}.git", temp_dir]
        result = subprocess.run(clone_cmd, capture_output=True, text=True)
        if result.returncode != 0:
            err_msg = result.stderr or "Unknown git clone error"
            logger.error(f"Clone failed: {err_msg}")
            send_event({
                "status": "failed",
                "error": "Failed to clone repository. Ensure the repo exists, is public, and is formatted correctly."
            })
            return

        # 2. Get commit hash to check cache
        commit_hash = get_git_commit_hash(temp_dir)
        cache_key = (repo_url, commit_hash)

        if cache_key in CACHE:
            logger.info(f"Cache hit for {repo_url} at commit {commit_hash}")
            send_event({
                "status": "completed",
                "message": "Loaded analysis from cache!",
                "result": CACHE[cache_key]
            })
            # Clean up cloned folder
            shutil.rmtree(temp_dir, onerror=remove_readonly)
            return

        # 3. Walk Repository files
        send_event({
            "status": "indexing",
            "message": "Indexing files and building tree structure..."
        })

        all_files = [] # List of tuples: (rel_path, full_path, filename)
        tree_paths = [] # List of rel_paths for tree building

        for root, dirs, files in os.walk(temp_dir):
            # Modify dirs in-place to ignore directories
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]

            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, temp_dir)
                rel_path_posix = rel_path.replace("\\", "/")
                
                # We always add valid text files to tree paths to render the hierarchy
                if file not in {'.DS_Store', 'Thumbs.db'}:
                    tree_paths.append(rel_path_posix)
                    
                if should_analyze_file(file, full_path):
                    all_files.append((rel_path_posix, full_path, file))

        # Sort files alphabetically for nice sequential analysis
        all_files.sort(key=lambda x: x[0])
        tree_structure = build_tree(tree_paths)

        # 4. Cap File Analysis
        total_files = len(all_files)
        truncated = False
        if total_files > 100:
            all_files = all_files[:100]
            truncated = True
            logger.info(f"Repository truncated from {total_files} to 100 files.")

        # 5. Summarize Files
        summaries = {}
        openai_key = os.getenv("OPENAI_API_KEY")
        anthropic_key = os.getenv("ANTHROPIC_API_KEY")
        offline_mode = os.getenv("OFFLINE_MODE", "false").lower() == "true"
        
        has_keys = bool(openai_key or anthropic_key)
        use_llm = has_keys and not offline_mode

        # Set up a clean event loop context to invoke async LLM generator inside thread
        async_loop = asyncio.new_event_loop()
        
        try:
            for idx, (rel_path, full_path, filename) in enumerate(all_files):
                send_event({
                    "status": "analyzing",
                    "current": idx + 1,
                    "total": len(all_files),
                    "file": rel_path
                })

                summary = None
                if use_llm:
                    try:
                        with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                            content = f.read()
                        # Call LLM summary async in the worker thread's internal loop
                        summary = async_loop.run_until_complete(
                            generate_llm_summary(content, filename, openai_key, anthropic_key)
                        )
                    except Exception as e:
                        logger.error(f"Error reading or LLM summarizing {rel_path}: {str(e)}")

                if not summary:
                    # Fallback or offline mode
                    summary = generate_static_summary(full_path, filename)

                summaries[rel_path] = summary
        finally:
            async_loop.close()

        # 6. Save results to cache
        result = {
            "owner": owner,
            "repo": repo,
            "tree": tree_structure,
            "summaries": summaries,
            "truncated": truncated,
            "total_files": total_files,
            "analyzed_files": len(all_files),
            "commit_hash": commit_hash,
            "mode": "LLM" if use_llm else "Offline Static Analysis"
        }
        
        CACHE[cache_key] = result

        send_event({
            "status": "completed",
            "message": "Analysis completed successfully!",
            "result": result
        })

    except Exception as e:
        logger.error(f"Task {task_id} failed: {str(e)}")
        send_event({
            "status": "failed",
            "error": f"An unexpected error occurred during processing: {str(e)}"
        })
    finally:
        # Clean up temp folder
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, onerror=remove_readonly)

@app.post("/api/analyze")
async def analyze_repo(request: AnalyzeRequest, background_tasks: BackgroundTasks):
    repo_url = request.repo_url.strip()
    if not repo_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Repository URL cannot be empty."
        )

    try:
        parse_github_url(repo_url)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    task_id = uuid.uuid4().hex
    
    # Initialize task structures
    QUEUES[task_id] = asyncio.Queue()
    TASKS[task_id] = {
        "repo_url": repo_url,
        "status": "pending"
    }

    # Dispatch to background thread pool to keep event loop free
    loop = asyncio.get_running_loop()
    background_tasks.add_task(analyze_repo_worker, task_id, repo_url, loop)

    return {"task_id": task_id}

@app.get("/api/stream/{task_id}")
async def stream_progress(task_id: str):
    if task_id not in QUEUES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Task ID not found or already completed."
        )

    async def event_generator():
        queue = QUEUES[task_id]
        try:
            while True:
                event = await queue.get()
                yield f"data: {json.dumps(event)}\n\n"
                
                # Terminate stream on completion or failure
                if event.get("status") in ("completed", "failed"):
                    break
        except asyncio.CancelledError:
            logger.info(f"Client disconnected from stream {task_id}")
        finally:
            # Clean up memory references
            QUEUES.pop(task_id, None)
            TASKS.pop(task_id, None)

    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive"
        }
    )

if __name__ == "__main__":
    import uvicorn
    # Read environment port or default to 8000
    port = int(os.getenv("PORT", 8000))
    host = os.getenv("HOST", "127.0.0.1")
    uvicorn.run("main:app", host=host, port=port, reload=True)
