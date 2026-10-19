# InBlock MVP Plan

## 1. MVP Goal
The MVP of InBlock is a focused study-support application that helps students block distracting apps, maintain a study timer, and verify learning progress through a short quiz before restoring access to the blocked content. The goal is to reduce digital distraction while encouraging active recall and material retention.

## 2. Core MVP Features

### A. User Setup
- User creates an account or starts with a guest profile
- User sets study duration (e.g. 15, 30, 45, or 60 minutes)
- User selects distracting apps or websites to block
- User uploads or inputs learning material
- User sets a simple study target

### B. Focus Session Engine
- Start a study timer
- Activate focus mode
- Block selected applications and websites
- Show a full-screen interruption reminder when the user tries to open a restricted app
- Prevent early exit until the study timer ends
- Display session progress and remaining time

### C. AI Study Support
- Provide AI summary of uploaded material
- Explain difficult concepts simply
- Generate a few practice questions from the study material
- Help students review material during the session

### D. Quiz Unlock Mechanism
- After the timer ends, generate a short quiz based on the uploaded material
- Evaluate user answers
- Require a minimum score threshold, such as 80%
- If the user fails, show the wrong questions again and allow retry
- Unlock restricted apps only after passing the quiz or finishing the study goal

### E. Session Summary
- Generate key takeaways from the session material
- Save a summary note for the user
- Keep study history in the application dashboard

## 3. MVP User Flow
1. User logs in and creates a study plan
2. User selects blocked apps and study duration
3. User uploads learning material
4. Study session begins with focus mode active
5. System blocks distracting apps during the timer
6. User studies using AI support if needed
7. Timer ends and quiz is generated
8. User answers the quiz and receives feedback
9. If the score is sufficient, access is restored
10. Summary and notes are saved in the user dashboard

## 4. MVP Functional Scope

### Must-Have Features
- Account setup and profile creation
- Study timer and focus mode
- App blocking for selected distractions
- Material upload for study resources
- Quiz generation after session completion
- Quiz scoring and unlock logic
- Summary generation and saved notes
- Session history dashboard

### Nice-to-Have for Later Versions
- Badge and streak system
- Full AI tutor chat
- Advanced analytics
- Team/group study rooms
- Institutional dashboard for universities

## 5. MVP Non-Functional Requirements
- Fast and responsive user experience
- Clear and simple dashboard
- Secure storage of user data
- Reliable session timer even when app is in background
- Reliable blocking of selected distraction apps
- Easy mobile-first design for students

## 6. Recommended MVP Architecture

### Frontend
- Mobile application using Flutter or React Native
- Simple UI for login, timer, blocked app settings, quiz, and summary view

### Backend
- FastAPI or NestJS
- Handles authentication, session logic, quiz generation requests, and API communication

### Database
- PostgreSQL for users, study sessions, quiz results, and summaries

### Storage
- Cloud storage (e.g. AWS S3 or Supabase Storage) for uploaded lecture notes and documents

### AI Layer
- LLM API to summarize content and generate quizzes

### Device Integration
- Android: Accessibility Service and Usage Stats API
- iOS: Screen Time and app restriction APIs

### Deployment
- AWS, GCP, or Azure
- Docker for backend deployment
- CI/CD pipeline for testing and release

## 7. MVP Deliverables
- Functional mobile MVP for study session control
- App blocking feature for selected distractions
- Timer and focus session flow
- Quiz unlock system
- Summary and notes dashboard
- Basic progress tracking data

## 8. MVP Status
Current status: Planning is complete. A browser-based UI prototype demonstrates setup, a timer, simulated app blocking, a basic quiz, and a summary display. The integrated Windows Python launcher opens a dedicated Chrome profile and activates URL monitoring when a focus session starts; it force-closes that managed Chrome instance if a selected supported site is opened. Neither prototype provides real mobile OS-level blocking, AI-generated learning content, account management, or persistent session history.

## 9. Next Step After MVP
The next implementation step should focus on building the first working prototype:
1. Build the mobile login and study setup screens
2. Implement reliable timer and focus mode behavior
3. Implement and test native app restrictions on Android
4. Connect material-based quiz generation and enforce the 80% pass threshold
5. Gate app access on quiz completion and add session history
6. Validate the MVP with a small student user group
