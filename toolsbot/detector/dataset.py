"""Training data for the task detector.

Training examples are generated from templates. The held-out test set
(HELDOUT) is written by hand in a different style so the reported scores are
not just the templates scoring themselves.
"""
from __future__ import annotations

import itertools
import random

INTENTS = [
    "chat", "question", "create_repo", "readme_edit", "add_collaborator",
    "project_setup", "code_change", "remember", "send_email",
]
ACTION_INTENTS = {"create_repo", "readme_edit", "add_collaborator", "project_setup",
                  "code_change", "remember", "send_email"}

REPOS = ["campus-events", "library-portal", "attendance-tracker", "hostel-mess-app", "fest-website",
         "lab-booking", "placement-prep", "canteen-orders", "club-hub", "notes-share", "bus-tracker",
         "ToolsBot", "smart-parking", "event-portal", "quiz-arena"]
USERS = ["vijay-k", "ananya22", "rahul-dev", "priya-s", "arjun007", "meera-codes", "karthik", "sneha-r"]
PREFIX = ["", "hey ", "hi, ", "bro ", "yo ", "pragatish ", "@pragatish ", "can someone ", "quick one: ",
          "hey team, ", "ok so ", "guys ", "pls "]
SUFFIX = ["", " please", " pls", " asap", " when you get a chance", " today", " thanks!", " 🙏", " before the review",
          " for the demo", " by tonight"]

T = {
    "create_repo": [
        "create a repo called {repo}", "make a new github repo named {repo} with a readme",
        "can you create a repository {repo} for our project", "set up a new repo {repo}",
        "we need a github repo for {repo}", "create the {repo} repo and add a good readme",
        "start a repository named {repo} with a description of the project",
        "open a new repo for the {repo} project", "spin up a git repo {repo}",
        "make a repo for our project and put a readme in it", "create a private repo {repo}",
        "new repository please, name it {repo}", "init a github repository called {repo} with readme",
        "create a repo with a readme explaining what {repo} does",
    ],
    "readme_edit": [
        "update the readme in {repo} to mention the team members", "fix the typo in the {repo} readme",
        "change the readme wording in {repo}", "add install steps to the readme of {repo}",
        "the readme of {repo} is outdated, update it", "add a features section to the {repo} readme",
        "reword the intro of the readme in {repo}", "add our mentor's name to the readme in {repo}",
        "put the setup instructions in the {repo} README", "edit README.md in {repo} to describe the API",
        "readme needs a license section in {repo}", "improve the readme for {repo}",
        "add a screenshots section to the readme", "rewrite the project description in the readme",
    ],
    "add_collaborator": [
        "add {user} as a collaborator on {repo}", "give {user} access to {repo}",
        "invite {user} to the {repo} repo", "add {user} to {repo} with write access",
        "can you add my friend {user} to the repo", "{user} needs push access to {repo}",
        "please add github user {user} to {repo}", "grant {user} access to our repository",
        "add {user} as a contributor in {repo}", "invite {user} to collaborate on {repo}",
        "share the {repo} repo with {user}", "make {user} a collaborator",
    ],
    "project_setup": [
        "set up a docker environment for {repo} and build a base prototype",
        "create a docker test environment for {repo}", "build the base prototype for {repo}",
        "scaffold the {repo} project with fastapi and docker", "make a dev environment in docker for our project",
        "install the dependencies and set up the project for {repo}", "create the starter code and docker setup",
        "set up the project structure and a working prototype", "bootstrap {repo} with a dockerfile and tests",
        "we need a working prototype of {repo} running in docker", "prepare the dev environment for {repo}",
        "create a base prototype with a database and an api for {repo}",
        "set up docker and install everything we need to start coding", "spin up a test environment for the app",
        "build a demo prototype so we can show the mentor", "set up the backend skeleton in a container",
    ],
    "code_change": [
        "change the port in main.py of {repo} to 9000", "fix the bug in the login function in {repo}",
        "rename the function get_events to list_events in {repo}", "add input validation to the signup endpoint",
        "update the api route in {repo} to return json", "change the page title in index.html of {repo}",
        "add a /health endpoint to the {repo} app", "fix the off by one error in the pagination code",
        "add logging to the main file in {repo}", "change the default page size to 20 in {repo}",
        "add a comment explaining the database code", "make the date field optional in the model",
        "edit app.py in {repo} to use environment variables", "refactor the event model in {repo}",
    ],
    "remember": [
        "remember that our demo is on friday", "remember that vijay handles the frontend",
        "note that the mentor wants weekly updates", "keep in mind we use fastapi for everything",
        "remember our deadline is the 20th", "save this: the review panel meets in lab 3",
        "remember that we always use python 3.12", "please remember the team lead is pragatish",
        "make a note that the database is sqlite", "remember my github username is pragatish616",
        "don't forget that the presentation is 10 minutes", "remember we prefer private repos",
    ],
    "send_email": [
        "email the mentor the repo link", "send an email to our mentor with today's progress",
        "mail the faculty that the prototype is ready", "draft and send an email to vijay about the demo",
        "send a mail to the team with the repo link", "email the professor the project summary",
        "write an email to the mentor saying the docker setup is done", "notify the mentor by email",
        "send the meeting summary to everyone by mail", "email the review panel our progress report",
    ],
    "question": [
        "what is our project about?", "when is the project review?", "who is our mentor?",
        "what tech stack are we using?", "what did we finish yesterday?", "which repo has the backend?",
        "what are the course outcomes for this project?", "how many members are in our team?",
        "what was the last commit you made?", "what does the campus events app do?",
        "what's the deadline for the prototype?", "how do I run the project locally?",
        "what did vijay ask for last time?", "what are the evaluation criteria?",
        "which port does the prototype run on?", "what is the course code for this project?",
        "can you explain how the approval flow works?", "what is our college name?",
    ],
    "chat": [
        "hi", "hello everyone", "good morning", "thanks a lot", "lol", "ok cool", "nice work",
        "see you tomorrow", "brb", "haha true", "great job team", "i'll be late today", "what's up",
        "awesome", "let's meet at 5", "sounds good", "did you watch the match yesterday",
        "i'm hungry, canteen?", "happy birthday!", "thank you so much", "okay", "noted", "👍",
        "hey how are you", "good night", "cool cool", "on my way", "can't make it today sorry",
    ],
}


def generate(seed: int = 7, per_intent: int = 110) -> list[tuple[str, str]]:
    rng = random.Random(seed)
    rows: list[tuple[str, str]] = []
    for intent, templates in T.items():
        combos = list(itertools.product(templates, PREFIX, SUFFIX))
        rng.shuffle(combos)
        seen: set[str] = set()
        for tpl, pre, suf in combos:
            if len(seen) >= per_intent:
                break
            text = (pre + tpl + suf).format(repo=rng.choice(REPOS), user=rng.choice(USERS))
            if intent == "chat" and rng.random() < 0.5:
                text = tpl
            if text not in seen:
                seen.add(text)
                rows.append((text, intent))
    rng.shuffle(rows)
    return rows


# Hand-written, never seen in training: realistic Slack messages.
HELDOUT: list[tuple[str, str]] = [
    ("Hey Pragatish, can you make a repo for campus-events with a proper README? Mentor wants to see it", "create_repo"),
    ("we should have a github repo for the hostel complaints project, call it hostel-care", "create_repo"),
    ("can u setup a new repo 'fest-tickets' and write a readme for it", "create_repo"),
    ("need a fresh repository for the robotics club site", "create_repo"),
    ("the readme on campus-events still says TODO in the intro, can we fix that", "readme_edit"),
    ("add how-to-run steps in the README of attendance-tracker", "readme_edit"),
    ("mention our mentor Dr. Ramesh in the readme", "readme_edit"),
    ("readme should list all 4 of us as contributors", "readme_edit"),
    ("please give vijay-k push rights to campus-events", "add_collaborator"),
    ("add ananya22 to the repo, she's doing the UI", "add_collaborator"),
    ("my github is rahul-dev, can you add me to the project repo", "add_collaborator"),
    ("Now can you get a docker environment ready for testing and show a base prototype?", "project_setup"),
    ("let's get the dev setup running in docker with all dependencies installed", "project_setup"),
    ("can we have a starter fastapi app with sqlite running in a container", "project_setup"),
    ("set up everything so I can start coding the backend tomorrow", "project_setup"),
    ("the events endpoint returns 500 when the list is empty, fix it in main.py", "code_change"),
    ("bump the default port to 8080 in the app", "code_change"),
    ("rename the 'venue' field to 'location' in the events model", "code_change"),
    ("add a search parameter to the events api", "code_change"),
    ("remember that the final review is on 22nd December", "remember"),
    ("note: our mentor prefers PDFs over slides", "remember"),
    ("keep in mind that vijay is the frontend person", "remember"),
    ("shoot an email to the mentor with the github link", "send_email"),
    ("mail Dr. Ramesh that the prototype is up", "send_email"),
    ("can you email the team the meeting notes", "send_email"),
    ("what's the plan for the final demo?", "question"),
    ("who is handling the database part?", "question"),
    ("which framework did we pick for the backend?", "question"),
    ("what did we decide about the deadline?", "question"),
    ("when do we have to submit the report?", "question"),
    ("haha that's hilarious", "chat"),
    ("ok see you in class", "chat"),
    ("thanks bro", "chat"),
    ("morning all ☀️", "chat"),
    ("anyone up for lunch?", "chat"),
    ("good work today guys", "chat"),
]
