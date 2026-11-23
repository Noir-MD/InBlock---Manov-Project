# InBlock Project To-Do List

## Current Progress Status
Status: The Windows desktop core is implemented, including local process blocking, persistent app/site lists, material-grounded AI tutoring and quiz generation through a configurable OpenAI-compatible API, session locking through quiz retries, and DPAPI-encrypted local history for completed sessions. Accounts, centralized history services, institutional integrations, and mobile OS restrictions are not implemented.

## Project Overview
InBlock is a study focus management and digital distraction blocker application designed to help university students stay focused during study sessions while improving material retention through AI-assisted study support and quiz-based unlocking.

## Completed Planning Tasks
- [x] Define the project problem and motivation
- [x] Draft the InBlock concept and value proposition
- [x] Identify the target users and use case
- [x] Describe the core product functions
- [x] Prepare the MVP scope and technical direction
- [x] Create the project to-do list

## Completed Prototype Demonstrations
- [x] Demonstrate the study setup, countdown timer, and quiz flow in the browser prototype
- [x] Provide a Windows Chrome URL guard that monitors its dedicated browser profile and closes it on configured blocked-domain navigation
- [x] Start the Windows Chrome URL guard automatically when a focus session starts
- [x] Add a local Python process watcher, atomic blocklist persistence, and restart recovery for locked sessions
- [x] Connect the browser UI to local blocklist, discovery, session, quiz-result, and SSE event endpoints
- [x] Enforce the 80% unlock threshold and keep process/site blocking active through quiz retries

## Core Product Functions

### 1. User Setup and Goal Configuration
- [ ] Create user account and profile
- [x] Set study duration (example: 15, 30, 45, or 60 minutes)
- [x] Select distracting apps or websites to block
- [ ] Define study goals and target session outcomes
- [x] Upload study materials as PDF, TXT, or Markdown files
- [ ] Save session preferences for future use

### 2. Focus Mode and Digital Restriction
- [x] Activate focus mode before starting a study session
- [x] Start countdown timer for study session
- [x] Block selected Windows processes and websites during focus mode (websites are monitored only in the dedicated Chrome window)
- [ ] Show full-screen pop-up reminder when a banned app is opened
- [x] Prevent ending a focus session from the UI before the unlock quiz is passed (stopping the local agent remains possible)
- [x] Keep session active until the timer is complete
- [ ] Alert user when the study session is nearly finished or completed

### 3. AI Study Assistance
- [x] Configure Gemini, OpenAI-compatible, or local AI endpoints, models, and encrypted API keys
- [x] Provide AI assistant for concept clarification
- [x] Summarize uploaded learning materials after a session
- [x] Highlight key points from study content in the session summary
- [x] Explain difficult concepts in simpler language
- [x] Generate practice questions based on uploaded material using a configurable AI API
- [x] Support users with academic questions during study mode

### 4. Quiz and Target Unlocking System
- [x] Automatically generate short quiz after study session ends
- [x] Create quiz questions from uploaded learning material
- [x] Evaluate student answers based on accuracy
- [x] Check if score meets the minimum target (at least 80% accuracy)
- [x] Show current score after incorrect submission
- [ ] Review previous incorrect questions before retrying
- [x] Repeat quiz until the target score is reached
- [x] Unlock restricted apps only after passing the quiz

### 5. Study Summary and Knowledge Consolidation
- [x] Generate a structured overview, key points, and glossary from study material
- [x] Provide a workspace for manual note creation alongside the generated summary
- [ ] Help users consolidate their understanding before ending the session
- [x] Save summary notes in encrypted local learning history

### 6. User Experience and System Support
- [x] Design simple and intuitive dashboard
- [x] Provide clear study session flow from setup to completion
- [x] Support accessibility and mobile-friendly interface
- [x] Store completed-session summaries and notes in a DPAPI-encrypted local SQLite database
- [x] Manage local session logs and learning history, including a history view and delete-all control
- [ ] Prepare for institutional or university partnerships

## Final Notes
This to-do list reflects the main functions described in the InBlock concept document, especially the core features of distraction blocking, AI assistance, quiz-based unlocking, and study summary generation.
