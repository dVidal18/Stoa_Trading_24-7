"""Setup configuration for STOA Trading Agent v2."""

from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as f:
    long_description = f.read()

with open("requirements.txt", "r", encoding="utf-8") as f:
    requirements = [line.strip() for line in f if line.strip() and not line.startswith("#")]

setup(
    name="stoa-trading-24",
    version="2.0.0",
    author="STOA Contributors",
    author_email="stoa.bot@icloud.com",
    description="Multi-market AI trading bot with Claude AI — 24/5 global execution",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/stoa-trading-24",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Financial and Insurance Industry",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Operating System :: OS Independent",
        "Topic :: Office/Business :: Financial :: Investment",
    ],
    python_requires=">=3.9",
    install_requires=requirements,
    entry_points={
        "console_scripts": [
            "stoa-trading=main_scheduler:main",
        ],
    },
    keywords="trading ai claude alpaca crypto stocks",
    project_urls={
        "Bug Reports": "https://github.com/yourusername/stoa-trading-24/issues",
        "Source": "https://github.com/yourusername/stoa-trading-24",
    },
)
