# MR Bot — Claude Constitution

## Overview
An MR Bot plugin that will use an LLM to analyze a project, and provide feedback on what needs on a PR(Pull Request). 
It would take the github project url as input. 
Then from there, any pull request on the github project. Would be analyze by the pr bot.

## Tech Stack
| Technology | Version |
| --- | --- |
| Python | 3.13 |

## Architectural Principles
- An MCP Plugin that would be use skills such as analyze the code, create a comment, resolving a comment.
- Use Claude Code as it's AI Agent, not codex, or opencode.

## Code Standards
- DRY
- Easy to read code
- Functions have a soft limit of 50 lines

## SDD Workflow

### Specification
Agent analyze github repo that has an input of this for example:
https://github.com/AliA1997/alsaqr-meetup

Acceptance Criteria:
When a PR Is created, it would automatically analyze the differences between the branch being merge into, and the branch being merged. 
It add comments suggesting code changes.

### Technical Planning
The MR Bot follows a Model Context Protocol (MCP) architecture, functioning as a bridge between the GitHub API and the Claude Code agent. The system is designed to transform GitHub Pull Request data into actionable context that the LLM can analyze and respond to via specialized tools.

### Architecture
The plugin operates as an MCP server using Python 3.13. It implements a set of tools that allow Claude Code to interact with a repository's lifecycle.
- **MCP Server Layer**: Handles communication protocol, tool registration, and resource exposure.
- **GitHub Interface**: A wrapper around the GitHub REST/GraphQL API to fetch diffs, pull request metadata, and file contents.
- **Agentic Logic**: Utilizes Claude Code to orchestrate the analysis process, determining which files require deep inspection based on the PR description and diff.

### Data Flow
1. **Initialization**: The user provides a GitHub URL. The bot validates the repository and identifies active Pull Requests.
2. **Context Gathering**: Upon selecting a PR, the bot fetches the `git diff` and the PR description. It uses the `fetch_file_content` tool to retrieve full source files for context around changed lines.
3. **Analysis Loop**: Claude Code processes the diff against project-specific coding standards. It identifies bugs, stylistic inconsistencies, or architectural concerns.
4. **Action Execution**:
   - **Comment Creation**: The agent calls `create_pr_comment` to post feedback directly to specific lines or the main PR thread.
   - **Resolution**: Once a user applies a fix, the agent utilizes `resolve_comment` to track the state of the review.

### Core Components
- **Repository Manager**: Handles authentication (GitHub Tokens) and maps project URLs to internal API endpoints.
- **Diff Processor**: Parses standard unified diff format into a structured object that the LLM can easily navigate.
- **Tool Registry**:
    - `get_pr_details`: Returns metadata and diff summary.
    - `read_repository_file`: Provides full file context for better LLM reasoning.
    - `submit_review_comment`: High-level tool for posting feedback.
    - `update_review_status`: Marks comments as resolved or needing further work.

### Dependencies
- **mcp**: The official Python SDK for Model Context Protocol integration.
- **PyGithub / httpx**: For asynchronous communication with the GitHub API.
- **Pydantic v2**: For robust data validation and schema definition of tool inputs/outputs.
- **python-dotenv**: For managing sensitive GitHub credentials.

### Performance & Limits
To ensure responsiveness, the bot implements "Context Pruning." Instead of sending the entire codebase, it prioritizes the PR diff and selectively pulls imported modules related to the changes. It leverages Python 3.13's performance improvements and structured concurrency for handling multiple API requests in parallel.

### Technical Breakdown
1. Initialize the Python 3.13 development environment and configure the Model Context Protocol (MCP) server framework to interface with Claude Code.
2. Implement a repository ingestion module that accepts GitHub URLs and authenticates using GitHub APIs to map project structures and active pull requests.
3. Develop the PR scanning logic to extract diff data, commit history, and existing conversation threads for newly opened or updated pull requests.
4. Build the Code Analysis skill by passing the extracted diffs and relevant file context to Claude Code, utilizing specialized prompts to identify logical errors, security vulnerabilities, and style inconsistencies.
5. Configure the "Create Comment" skill to map LLM feedback to specific file paths and line numbers, posting them directly to the GitHub PR interface.
6. Implement the "Resolve Comment" skill logic to track the status of bot-generated feedback, automatically marking issues as resolved when detected changes satisfy the initial requirements.
7. Integrate a project-level context builder that feeds global repository standards and documentation into the LLM to ensure analysis aligns with existing project patterns.
8. Establish an MCP tool registry that exposes these capabilities (analyze, comment, resolve) as executable functions for the AI agent to call autonomously during a PR review cycle.
9. Conduct a feedback loop test to ensure the bot correctly identifies new commits on an open PR and updates its analysis without duplicating previous comments.

### Implementation
The implementation follows a modular Model Context Protocol (MCP) architecture, where the bot acts as a server providing specialized tools to Claude Code for repository interaction and analysis.

### Core File Structure
- `src/mr_bot/main.py`: Entry point initializing the FastMCP server.
- `src/mr_bot/github_integration.py`: Wrapper for the GitHub REST API using `PyGithub` or `httpx` to fetch diffs and manage comments.
- `src/mr_bot/tools/`: Directory containing tool definitions for PR analysis, comment creation, and resolution.
- `src/mr_bot/schema.py`: Pydantic models for PR data and LLM feedback structures.

### Validation
To ensure the MR Bot implementation aligns with the specification, follow this three-tiered validation process:

Automated Testing Suite
- Unit Tests: Use pytest to validate core Python 3.13 logic, specifically the PR diff parsing engine and the feedback generation prompts.
- MCP Tool Validation: Use the MCP Inspector to verify that skills (analyze_code, create_comment, resolve_comment) are correctly defined and return schema-compliant JSON.
- Integration Tests: Mock the GitHub API to simulate PR events. Ensure the bot correctly identifies changed files and extracts relevant code blocks for the LLM.

Functional Acceptance Criteria
- Input Processing: Verify the bot correctly accepts a GitHub project URL and identifies all active pull requests.
- Analysis Quality: Confirm the LLM feedback is technical, actionable, and specific to the lines of code changed in the PR.
- Skill Execution: 
    - The `create_comment` skill must place a comment on the exact line of code identified in the analysis.
    - The `resolve_comment` skill must trigger only after a new commit addresses the previously flagged issue.
- Claude Code Integration: Verify that Claude Code can autonomously call the MCP tools in a loop to complete a full PR review cycle without human intervention.

Manual Verification & Quality Control
- PR Walkthrough: Perform a "dummy PR" test where intentional bugs or style violations are introduced. Verify the bot catches these and ignores unrelated files.
- Rate Limit Handling: Monitor logs to ensure the bot handles GitHub API and LLM token limits gracefully using backoff strategies.
- Feedback Loop: Review a sample of bot-generated comments for "hallucinations" (e.g., suggesting fixes for code that doesn't exist) to refine the system prompt.

