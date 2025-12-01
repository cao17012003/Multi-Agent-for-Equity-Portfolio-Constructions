#!/usr/bin/env python3
"""
Script to diagnose and fix LLM/importlib issues
"""

import sys
import os

print("="*60)
print("DIAGNOSING LLM ISSUES")
print("="*60)
print()

# 1. Check Python version
print("1. Python Version:")
print(f"   {sys.version}")
print(f"   Version info: {sys.version_info}")
print()

# 2. Check importlib.metadata
print("2. Checking importlib.metadata:")
try:
    import importlib.metadata as metadata
    print("   ✅ importlib.metadata imported successfully")
    
    # Check if packages_distributions exists
    if hasattr(metadata, "packages_distributions"):
        print("   ✅ packages_distributions() available")
        # Try calling it
        try:
            dists = metadata.packages_distributions()
            print(f"   ✅ packages_distributions() works - found {len(dists)} packages")
        except Exception as e:
            print(f"   ❌ packages_distributions() failed: {e}")
    else:
        print("   ❌ packages_distributions() NOT available")
        print("   💡 Try: pip install --upgrade importlib-metadata")
        
except ImportError as e:
    print(f"   ❌ Cannot import importlib.metadata: {e}")
    print("   💡 Python version too old? Need Python 3.8+")
print()

# 3. Check google.generativeai
print("3. Checking google.generativeai:")
try:
    import google.generativeai as genai
    print("   ✅ google.generativeai imported")
    print(f"   Version: {genai.__version__ if hasattr(genai, '__version__') else 'unknown'}")
    
    # Check if API key is set
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        print(f"   ✅ GEMINI_API_KEY set ({api_key[:10]}...)")
        
        # Try to configure
        try:
            genai.configure(api_key=api_key)
            print("   ✅ genai.configure() successful")
            
            # Test model creation
            try:
                model = genai.GenerativeModel("gemini-2.0-flash-exp")
                print("   ✅ Model created successfully")
            except Exception as e:
                print(f"   ⚠️  Model creation failed: {e}")
        except Exception as e:
            print(f"   ❌ genai.configure() failed: {e}")
    else:
        print("   ⚠️  GEMINI_API_KEY not set")
        
except ImportError as e:
    print(f"   ❌ Cannot import google.generativeai: {e}")
    print("   💡 Try: pip install google-generativeai")
except Exception as e:
    print(f"   ❌ Error: {e}")
print()

# 4. Check OpenAI
print("4. Checking OpenAI:")
try:
    import openai
    print("   ✅ openai imported")
    print(f"   Version: {openai.__version__ if hasattr(openai, '__version__') else 'unknown'}")
    
    api_key = os.getenv("OPENAI_API_KEY")
    if api_key:
        print(f"   ✅ OPENAI_API_KEY set ({api_key[:10]}...)")
    else:
        print("   ⚠️  OPENAI_API_KEY not set")
except ImportError:
    print("   ⚠️  openai not installed")
print()

# 5. Recommendations
print("="*60)
print("RECOMMENDATIONS:")
print("="*60)

issues = []

# Check Python version
if sys.version_info < (3, 8):
    issues.append("❌ Python < 3.8 - upgrade to Python 3.8+")

# Check importlib
try:
    import importlib.metadata as metadata
    if not hasattr(metadata, "packages_distributions"):
        issues.append("❌ importlib.metadata outdated - run: pip install --upgrade importlib-metadata")
except:
    issues.append("❌ importlib.metadata missing - run: pip install importlib-metadata")

# Check google-generativeai
try:
    import google.generativeai as genai
except:
    issues.append("❌ google-generativeai not installed - run: pip install google-generativeai")

# Check API keys
if not os.getenv("GEMINI_API_KEY") and not os.getenv("OPENAI_API_KEY"):
    issues.append("⚠️  No LLM API keys set - set GEMINI_API_KEY or OPENAI_API_KEY")

if issues:
    print()
    for issue in issues:
        print(f"  {issue}")
    print()
    print("QUICK FIX:")
    print("  pip install --upgrade google-generativeai importlib-metadata")
    print("  export GEMINI_API_KEY='your-key-here'")
else:
    print("  ✅ All checks passed! LLM should work.")

print()
print("="*60)
