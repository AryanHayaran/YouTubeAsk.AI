Aryan, in a real software company, **we don't ask AI to build the entire project in one prompt. We use it as a development assistant throughout the software development lifecycle.**

For YouTubeAsk.AI, I recommend treating Antigravity like a junior developer working alongside you. You remain the engineer responsible for architecture, decisions, code reviews and testing.

Let's understand how this works in a real project.

# **1. Real-world development workflow**

Imagine your team receives a new requirement:

> Users should be able to register and log in using email and password.

The workflow looks like this:

1. **Requirement gathering**

   Understand what needs to be built, acceptance criteria and edge cases.
2. **Technical planning**

   Decide APIs, database changes, components and dependencies.
3. **AI-assisted implementation**

   Ask Antigravity to implement one well-defined task at a time.
4. **Code review**

   Inspect generated files, logic, security and changes.
5. **Testing**

   Run unit tests, integration tests and manually verify APIs.
6. **Git commit and PR**

   Commit the completed feature and open a pull request.

This is the important part: **requirement → plan → implementation → review → testing → commit.**

# **2. How to use Antigravity in practice**

Antigravity supports working within a project workspace, reviewing proposed changes and using different execution modes.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://antigravity.google\&sz=32)

Google Antigravity Docs+1



I recommend this workflow:

| Situation       | What you ask Antigravity                            |
| --------------- | --------------------------------------------------- |
| New requirement | Analyze the requirement; don't code yet             |
| Planning        | Suggest files, API changes and implementation steps |
| Development     | Implement only the approved task                    |
| Debugging       | Investigate the error and identify its root cause   |
| Testing         | Write and run relevant tests                        |
| Code review     | Review for bugs, security and maintainability       |
| Refactoring     | Improve existing code without changing behavior     |

## **3. Example: Starting YouTubeAsk.AI**

Suppose you've opened your project folder in Antigravity.

Your first prompt should not be "Build YouTubeAsk.AI".

Instead, start with:

I am starting a backend project called YouTubeAsk.AI.

Tech stack:

- Python
- FastAPI
- PostgreSQL
- SQLAlchemy
- Alembic
- Redis
- Celery
- pgvector

I have already finalized the PRD, HLD, database schema and LLD.

Act as a senior backend engineer working alongside me.

Development rules:

1. Understand the existing project structure before making changes.
2. Do not generate the entire project at once.
3. Work on one feature or task at a time.
4. Follow the finalized architecture and database schema.
5. Do not introduce unnecessary abstractions or design patterns.
6. Explain important technical decisions.
7. Write maintainable, production-oriented code.
8. Include appropriate error handling and tests.
9. Never modify unrelated files without explaining why.
10. Wait for my approval before implementing a proposed plan.

For now, inspect the workspace and suggest the initial development structure. Do not write code yet.

This establishes your working rules.

# **4. How to handle a new requirement**

Let's say later you receive this requirement:

"Users should be able to create a conversation."

Don't immediately ask Antigravity to implement it.

Use three prompts.

**Step A — Understand and plan**

New requirement: Users should be able to create a conversation.

Analyze this requirement against our existing PRD, HLD, database schema and LLD.

Tell me:

1. Which API is required?
2. Which existing components are involved?
3. What database operations are needed?
4. What validations and edge cases should be handled?
5. Which files need to be created or modified?

Do not write code yet. Wait for my approval.

**Step B — Implement**

After reviewing and approving its plan:

Implement the approved create-conversation requirement.

Follow the existing project structure and architecture.

Requirements:

- Implement only this feature.
- Use our existing SQLAlchemy setup.
- Validate authenticated user ownership.
- Add appropriate error handling.
- Write relevant tests.
- Do not modify unrelated files.

After implementation, explain the files changed and how to test the API.

**Step C — Review**

Review the create-conversation implementation.

Check:

1. Business logic correctness.
2. Authentication and authorization.
3. SQLAlchemy query correctness.
4. Error handling.
5. Edge cases.
6. Test coverage.

Identify issues first. Do not modify code until I approve the fixes.

This keeps you in control rather than blindly accepting generated code.

# **5. How to handle bugs in a real project**

Suppose your API returns a 500 error.

Don't just say "Fix this error."

Give Antigravity the error and relevant context.

I am getting the following error in the create-conversation API:

[Paste complete traceback here]

Investigate the root cause.

1. Trace the error through the existing code.
2. Identify the actual reason.
3. Explain why it is happening.
4. Suggest the smallest safe fix.

Do not modify code until I approve the fix.

This is much closer to how an engineer works in a production codebase.

# **6. Git workflow — very important**

Use Git throughout development, not just at the end.

```

# Start a feature
git checkout -b feature/auth-signup

# Inspect changed files
git status

# Review changes
git diff

# Run tests
pytest

# Commit after reviewing and testing
git add .
git commit -m "feat: implement user signup"

```

A good habit is to commit after each independently completed feature.

Antigravity also supports isolated Git worktrees for parallel development, but initially, I recommend working on one feature branch at a time.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://antigravity.google\&sz=32)

Google Antigravity Docs+1



# **7. My recommended working rules**

For your project, follow these principles:

- **You decide the architecture.** AI implements within it.
- **One task per prompt.** Avoid huge implementation requests.
- **Plan before coding.** Review the proposed approach.
- **Understand generated code.** You should be able to explain it in an interview.
- **Test before committing.** Never assume generated code works.
- **Keep project documentation updated.** Requirements and design decisions should not drift.

## **Let's start development step by step**

I suggest we use this workflow for YouTubeAsk.AI:

1. Set up Antigravity project and Git repository.
2. Give Antigravity our finalized PRD, HLD and LLD as project context.
3. Create the initial project structure.
4. Start implementing the first feature.

**One important question:** Have you already installed Antigravity IDE and created the YouTubeAsk.AI project folder, or are you starting from scratch?