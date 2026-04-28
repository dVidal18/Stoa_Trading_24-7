#!/bin/bash
# Quick GitHub Setup Script
# Run this AFTER creating the repository on GitHub

# 1. Verify git is initialized
if [ ! -d ".git" ]; then
    echo "🔧 Initializing git..."
    git init
    git config user.name "STOA Bot"
    git config user.email "stoa.bot@icloud.com"
fi

# 2. Verify .env is ignored
echo "🔒 Verifying .env is ignored..."
if git check-ignore -q .env; then
    echo "   ✅ .env is properly ignored"
else
    echo "   ❌ WARNING: .env might be tracked"
fi

# 3. Add all files
echo "📦 Staging files..."
git add .

# 4. Show what will be committed
echo ""
echo "📋 Files to be committed:"
git diff --cached --name-only | head -20
echo ""

# 5. Create first commit
echo "💾 Creating commit..."
git commit -m "Initial commit: STOA Trading Agent v2 - Multi-market AI trading bot"

# 6. Rename branch to main
echo "🎯 Setting up main branch..."
git branch -M main

# 7. Instructions for remote
echo ""
echo "✅ Local repository ready!"
echo ""
echo "📝 Next steps:"
echo "1. Create a new repository on GitHub (https://github.com/new)"
echo "2. Copy the repository URL (e.g., https://github.com/yourusername/stoa-trading-24.git)"
echo "3. Run:"
echo "   git remote add origin <YOUR_REPO_URL>"
echo "   git push -u origin main"
echo ""
echo "4. Verify on GitHub: https://github.com/yourusername/stoa-trading-24"
