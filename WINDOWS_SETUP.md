# Windows Setup Guide

## Issue: Frontend Container Fails on Windows

If you see errors like:
```
/app/node_modules/.bin/next: exec: line 33: node.exe: not found
exec /docker-entrypoint.sh: no such file or directory
```

This is a **line ending issue** - Windows uses different line endings than Linux.

## Quick Fix

### Option 1: Re-clone with correct line endings (Recommended)

```bash
# Configure Git to handle line endings properly
git config --global core.autocrlf false
git config --global core.eol lf

# Re-clone the repository
cd ..
rm -rf BlockWeave
git clone <repository-url> BlockWeave
cd BlockWeave

# Build and start
docker compose build --no-cache
docker compose up -d
```

### Option 2: Fix existing clone

```bash
# Convert line endings for shell scripts
dos2unix backend/docker-entrypoint.sh

# If dos2unix not installed:
# Download from: https://sourceforge.net/projects/dos2unix/
# Or use PowerShell:
# (Get-Content backend/docker-entrypoint.sh -Raw) -replace "`r`n","`n" | Set-Content backend/docker-entrypoint.sh -NoNewline

# Rebuild containers
docker compose build --no-cache
docker compose up -d
```

### Option 3: Use Git Bash (Easiest)

Instead of Windows CMD or PowerShell, use **Git Bash** which handles Unix commands properly:

1. Right-click in project folder
2. Select "Git Bash Here"
3. Run Docker commands from Git Bash:
   ```bash
   docker compose up -d
   ```

## Prevention (For Future Clones)

The repository now includes `.gitattributes` which automatically handles line endings. If you clone again, it will work correctly.

## Verification

After fixing, check the containers:
```bash
docker compose ps
```

All containers should show "running" status:
- ✅ postgres
- ✅ neo4j
- ✅ redis
- ✅ hadoop-namenode
- ✅ hadoop-datanode
- ✅ spark-master
- ✅ spark-worker
- ✅ backend
- ✅ frontend

> **Resource Tip:** Running Neo4j, Hadoop HDFS, and Apache Spark together works best when Docker Desktop is allocated at least **6–8 GB RAM** (Settings → Resources → Memory).

If frontend still fails, check logs:
```bash
docker compose logs frontend
```

## Why This Happens

- **Windows** uses `\r\n` (CRLF) for line endings
- **Linux/Mac** uses `\n` (LF) for line endings
- Docker containers run **Linux**, so shell scripts must have LF endings
- When you clone on Windows, Git may convert LF → CRLF
- Linux can't execute shell scripts with CRLF line endings

## Additional Windows-Specific Issues

### Port Already in Use

If you see "port already in use":
```bash
# Check what's using the port
netstat -ano | findstr :3000
netstat -ano | findstr :8000
netstat -ano | findstr :8080
netstat -ano | findstr :9870

# Kill the process (replace PID with actual number)
taskkill /PID <process_id> /F
```

### WSL2 (Windows Subsystem for Linux)

If using Docker Desktop with WSL2 backend:
```bash
# Clone inside WSL2 instead of Windows filesystem
wsl
cd ~
git clone <repository-url>
cd BlockWeave
docker compose up -d
```

This avoids all line ending issues.

## Still Having Issues?

1. **Restart Docker Desktop**
   - Right-click Docker Desktop system tray icon
   - Select "Restart Docker Desktop"

2. **Clean Docker completely**
   ```bash
   docker compose down -v
   docker system prune -a --volumes
   docker compose up -d
   ```

3. **Check Docker Desktop Settings**
   - Settings → General → "Use WSL 2 based engine" should be checked
   - Settings → Resources → File Sharing → Add your project folder

4. **Use WSL2 Ubuntu**
   - Install WSL2: `wsl --install`
   - Clone and run everything inside Ubuntu
   - Access via: `\\wsl$\Ubuntu\home\<username>\BlockWeave`

## TL;DR for Windows Users

```bash
# Before cloning (one-time setup)
git config --global core.autocrlf false
git config --global core.eol lf

# Clone
git clone <repo-url>

# Build and run
docker compose build --no-cache
docker compose up -d
```

Or just use WSL2 Ubuntu and avoid Windows filesystem entirely.
