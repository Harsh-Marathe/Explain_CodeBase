import re
import os
import ast
import httpx
import logging
from typing import Tuple, List, Dict, Any, Optional

logger = logging.getLogger("explain-codebase")

# Allowed code/text extensions for analysis
SUPPORTED_EXTENSIONS = {
    '.py', '.js', '.jsx', '.ts', '.tsx', '.html', '.css', 
    '.rs', '.go', '.java', '.c', '.cpp', '.h', '.hpp', 
    '.cs', '.sh', '.rb', '.php', '.kt', '.kts', '.swift', 
    '.sql', '.json', '.yaml', '.yml', '.toml', '.md', '.xml'
}

# Directories to entirely skip during file tree walking
IGNORED_DIRS = {
    '.git', 'node_modules', 'venv', '.venv', '__pycache__', 
    '.idea', '.vscode', 'dist', 'build', 'target', 'out', 
    '.next', '.svelte-kit', '.nuxt', 'coverage', 'htmlcov', 
    '.pytest_cache', '.mypy_cache', '.yarn', '.npm', 'bower_components'
}

# Specific filenames to skip (e.g. lockfiles, systems files)
IGNORED_FILES = {
    'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 
    'poetry.lock', 'Cargo.lock', 'Gemfile.lock', 'composer.lock', 
    'mix.lock', '.DS_Store', 'Thumbs.db', 'LICENSE', 'LICENCE'
}

def parse_github_url(url: str) -> Tuple[str, str]:
    """
    Parses a GitHub URL to extract (owner, repo).
    Raises ValueError if URL is invalid.
    """
    # Clean URL (remove trailing slashes, spaces, query params)
    url = url.strip().split('?')[0].rstrip('/')
    
    # Match various GitHub URL patterns
    # e.g., https://github.com/owner/repo or http://github.com/owner/repo.git or github.com/owner/repo
    pattern = r'(?:https?://)?(?:www\.)?github\.com/([^/]+)/([^/]+?)(?:\.git)?$'
    match = re.search(pattern, url)
    if not match:
        raise ValueError("Invalid GitHub URL. Format should be: https://github.com/owner/repo")
        
    owner, repo = match.groups()
    return owner, repo

def is_binary_file(filepath: str) -> bool:
    """
    Checks if a file is binary by looking for null bytes in the first 8000 bytes.
    """
    try:
        with open(filepath, 'rb') as f:
            chunk = f.read(8000)
            return b'\x00' in chunk
    except Exception:
        return True # Treat as binary if we can't read it

def should_analyze_file(filename: str, filepath: str) -> bool:
    """
    Checks if the file should be analyzed based on name, extension, and binary checks.
    """
    if filename in IGNORED_FILES:
        return False
        
    _, ext = os.path.splitext(filename)
    ext = ext.lower()
    
    if ext not in SUPPORTED_EXTENSIONS:
        return False
        
    if is_binary_file(filepath):
        return False
        
    # Cap single file size at 500 KB to avoid huge API payloads or static parsing performance hits
    try:
        if os.path.getsize(filepath) > 500 * 1024:
            return False
    except Exception:
        return False
        
    return True

def analyze_python_ast(content: str) -> str:
    """
    Uses Python's ast module to statically analyze Python files.
    """
    try:
        tree = ast.parse(content)
        docstring = ast.get_docstring(tree)
        
        imports = []
        classes = []
        functions = []
        
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    for name in node.names:
                        imports.append(name.name)
                else:
                    if node.module:
                        imports.append(node.module)
            elif isinstance(node, ast.ClassDef):
                classes.append(node.name)
            elif isinstance(node, ast.FunctionDef):
                functions.append(node.name)
                
        summary_parts = ["Python source file."]
        if docstring:
            # Shorten docstring
            clean_doc = " ".join([line.strip() for line in docstring.split('\n') if line.strip()])
            if len(clean_doc) > 120:
                clean_doc = clean_doc[:117] + "..."
            summary_parts.append(f"Module documentation: \"{clean_doc}\"")
        if imports:
            summary_parts.append(f"Imports: {', '.join(imports[:5])}" + ("..." if len(imports) > 5 else ""))
        if classes:
            summary_parts.append(f"Defines Classes: {', '.join(classes[:5])}" + ("..." if len(classes) > 5 else ""))
        if functions:
            summary_parts.append(f"Defines Functions: {', '.join(functions[:8])}" + ("..." if len(functions) > 8 else ""))
            
        if len(summary_parts) == 1:
            lines = len(content.splitlines())
            return f"Python source file containing {lines} lines of code."
            
        return " ".join(summary_parts)
    except Exception as e:
        # Fallback to lines count on error
        lines = len(content.splitlines())
        return f"Python source file containing {lines} lines of code (AST parsing failed)."

def analyze_js_ts_regex(content: str) -> str:
    """
    Uses regex patterns to statically analyze JavaScript and TypeScript files.
    """
    # Find import names/packages
    imports_match = re.findall(r'(?:import\s+.*?\s+from\s+[\'"](.+?)[\'"]|require\([\'"](.+?)[\'"]\))', content)
    imports = []
    for match in imports_match:
        val = match[0] or match[1]
        if val:
            imports.append(val)
            
    # Find classes
    classes = re.findall(r'class\s+(\w+)', content)
    
    # Find functions (handles standard, arrow, and async functions)
    functions_match = re.findall(r'(?:function\s+(\w+)|const\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)', content)
    functions = []
    for match in functions_match:
        val = match[0] or match[1]
        if val:
            functions.append(val)
            
    # JSDoc comment search
    jsdoc = re.search(r'/\*\*([\s\S]*?)\*/', content)
    docstring = ""
    if jsdoc:
        doc = jsdoc.group(1).replace('*', '').strip()
        doc_lines = [line.strip() for line in doc.split('\n') if line.strip()]
        docstring = " ".join(doc_lines[:3])
        if len(docstring) > 120:
            docstring = docstring[:117] + "..."

    summary_parts = ["JavaScript/TypeScript source file."]
    if docstring:
        summary_parts.append(f"Description: \"{docstring}\"")
    if imports:
        summary_parts.append(f"Imports modules: {', '.join(imports[:5])}" + ("..." if len(imports) > 5 else ""))
    if classes:
        summary_parts.append(f"Defines Classes: {', '.join(classes[:5])}" + ("..." if len(classes) > 5 else ""))
    if functions:
        summary_parts.append(f"Defines Functions: {', '.join(functions[:8])}" + ("..." if len(functions) > 8 else ""))
        
    if len(summary_parts) == 1:
        lines = len(content.splitlines())
        return f"JavaScript/TypeScript file containing {lines} lines of code."
        
    return " ".join(summary_parts)

def generate_static_summary(filepath: str, filename: str) -> str:
    """
    Inspects file contents locally to generate a structural code summary.
    """
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
    except Exception as e:
        return f"Unable to read file content: {str(e)}"
        
    _, ext = os.path.splitext(filename)
    ext = ext.lower()
    
    if ext == '.py':
        return analyze_python_ast(content)
    elif ext in {'.js', '.jsx', '.ts', '.tsx'}:
        return analyze_js_ts_regex(content)
    elif ext == '.md':
        # Find first header
        match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
        title = match.group(1).strip() if match else "No title"
        lines = len(content.splitlines())
        return f"Markdown documentation file. Heading: \"{title}\". Total lines: {lines}."
    elif ext in {'.json', '.toml', '.yaml', '.yml'}:
        lines = len(content.splitlines())
        return f"Configuration/data file in {ext.upper()[1:]} format. Total lines: {lines}."
    elif ext == '.html':
        scripts = len(re.findall(r'<script', content, re.I))
        styles = len(re.findall(r'<style', content, re.I))
        return f"HTML document with {scripts} script tags and {styles} style tags."
    elif ext == '.css':
        selectors = len(re.findall(r'\}', content))
        return f"CSS stylesheet defining approximately {selectors} style declarations."
    else:
        lines = len(content.splitlines())
        return f"Source file ({ext.upper()[1:]}) containing {lines} lines of code."

async def generate_llm_summary(
    content: str, 
    filename: str, 
    openai_key: Optional[str] = None, 
    anthropic_key: Optional[str] = None
) -> Optional[str]:
    """
    Calls Anthropic or OpenAI API using standard HTTP post via httpx.
    Returns None if api calls fail or are not configured.
    """
    # Truncate content to ~4000 characters to keep payloads and latency small
    truncated_content = content[:4000]
    if len(content) > 4000:
        truncated_content += "\n\n... [Content Truncated for API limit] ..."

    prompt = (
        f"Analyze the following code file and write a concise 2-3 sentence plain-English summary explaining its purpose, "
        f"what it exports/defines (like key classes/functions), and how it fits into the project.\n\n"
        f"Filename: {filename}\n"
        f"Content:\n```\n{truncated_content}\n```"
    )

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if anthropic_key:
                # Call Anthropic API
                headers = {
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json"
                }
                payload = {
                    "model": "claude-3-5-sonnet-20241022",
                    "max_tokens": 150,
                    "messages": [{"role": "user", "content": prompt}]
                }
                response = await client.post(
                    "https://api.anthropic.com/v1/messages", 
                    headers=headers, 
                    json=payload
                )
                if response.status_code == 200:
                    data = response.json()
                    return data["content"][0]["text"].strip()
                else:
                    logger.error(f"Anthropic API error {response.status_code}: {response.text}")
                    
            elif openai_key:
                # Detect OpenRouter key and handle routing
                is_openrouter = openai_key.strip().startswith("sk-or-")
                
                if is_openrouter:
                    url = "https://openrouter.ai/api/v1/chat/completions"
                    model_name = "openai/gpt-4o-mini"
                    headers = {
                        "Authorization": f"Bearer {openai_key.strip()}",
                        "HTTP-Referer": "http://127.0.0.1:8000",
                        "X-Title": "Explain This Codebase",
                        "content-type": "application/json"
                    }
                else:
                    url = "https://api.openai.com/v1/chat/completions"
                    model_name = "gpt-4o-mini"
                    headers = {
                        "Authorization": f"Bearer {openai_key.strip()}",
                        "content-type": "application/json"
                    }

                payload = {
                    "model": model_name,
                    "max_tokens": 150,
                    "messages": [
                        {
                            "role": "system", 
                            "content": "You are a professional software engineer summarizing codebase files in natural, plain English."
                        },
                        {"role": "user", "content": prompt}
                    ]
                }
                
                response = await client.post(
                    url, 
                    headers=headers, 
                    json=payload
                )
                if response.status_code == 200:
                    data = response.json()
                    return data["choices"][0]["message"]["content"].strip()
                else:
                    logger.error(f"LLM API error {response.status_code}: {response.text}")
    except Exception as e:
        logger.error(f"LLM API request exception: {str(e)}")
        
    return None

def build_tree(file_paths: List[str]) -> List[Dict[str, Any]]:
    """
    Builds a nested directory tree structure from a flat list of POSIX relative file paths.
    Sorts folders first, then files, then alphabetically.
    """
    root = {"children": {}}
    
    for path in file_paths:
        parts = path.split('/')
        current = root
        current_path = ""
        for i, part in enumerate(parts):
            if current_path:
                current_path += "/" + part
            else:
                current_path = part
                
            is_file = (i == len(parts) - 1)
            
            if part not in current["children"]:
                current["children"][part] = {
                    "name": part,
                    "type": "file" if is_file else "folder",
                    "path": current_path,
                }
                if not is_file:
                    current["children"][part]["children"] = {}
            current = current["children"][part]
            
    def to_list(node):
        if "children" in node:
            children_list = []
            for child in node["children"].values():
                children_list.append(to_list(child))
            # Folders first, then files, then alphabetical order
            children_list.sort(key=lambda x: (x["type"] != "folder", x["name"].lower()))
            node["children"] = children_list
        return node

    result = []
    for child in root["children"].values():
        result.append(to_list(child))
    result.sort(key=lambda x: (x["type"] != "folder", x["name"].lower()))
    return result
