import argparse
import requests
import json
import logging
from datetime import datetime
import urllib.parse
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, Toplevel
from threading import Thread
import subprocess
import os
import platform
import getpass  # For fetching Windows username

def setup_logging():
    """Set up logging to file and console with optimized verbosity."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('gerrit_script.log'),
            logging.StreamHandler()
        ]
    )

def load_preferences():
    """Load user preferences from a JSON file."""
    try:
        with open('user_preferences.json', 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {'username': '', 'password': '', 'urls': {}}

def save_preferences(username, password, url):
    """Save user preferences to a JSON file."""
    preferences = load_preferences()
    preferences['username'] = username.lower()  # Store username in lowercase
    preferences['password'] = password  # Store password
    if url:
        preferences['urls'][url] = preferences['urls'].get(url, 0) + 1
    try:
        with open('user_preferences.json', 'w') as f:
            json.dump(preferences, f, indent=4)
        logging.info("Saved user preferences to user_preferences.json")
    except IOError as e:
        logging.error(f"Failed to save preferences: {e}")

def get_most_frequent_url():
    """Get the most frequently used Gerrit URL from preferences."""
    preferences = load_preferences()
    urls = preferences.get('urls', {})
    if not urls:
        return ''
    return max(urls, key=urls.get)

def strip_gerrit_prefix(response_text):
    """Remove Gerrit's JSON hijacking prefix )]}'\n from the response."""
    prefix = ")]}'\n"
    return response_text[len(prefix):] if response_text.startswith(prefix) else response_text

def parse_gerrit_response(response):
    """Parse Gerrit API response, handling the prefix."""
    try:
        return json.loads(strip_gerrit_prefix(response.text))
    except json.JSONDecodeError as e:
        logging.error(f"Failed to parse JSON: {e}")
        raise

def check_server_connection(base_url, auth):
    """Check connection to Gerrit server with detailed error handling."""
    status_url = f'{base_url}/a/config/server/info'
    try:
        response = requests.get(status_url, auth=auth, timeout=10)
        response.raise_for_status()
        server_info = parse_gerrit_response(response)
        logging.info(f"Connected to Gerrit server version {server_info.get('version', 'unknown')}")
        return True, "Connection successful"
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 401:
            return False, "Authentication failed: Invalid username or password"
        elif e.response.status_code == 403:
            return False, "Permission denied: Check user permissions"
        return False, f"HTTP error: {e.response.status_code}"
    except requests.exceptions.ConnectionError:
        return False, "Network error: Cannot reach Gerrit server"
    except requests.exceptions.Timeout:
        return False, "Connection timed out"
    except json.JSONDecodeError:
        return False, "Server response invalid: JSON parsing error"
    except requests.RequestException as e:
        return False, f"Unexpected error: {str(e)}"

def search_users(base_url, auth, query):
    """Search for users in Gerrit based on input query."""
    url = f'{base_url}/a/accounts/?suggest&q={urllib.parse.quote(query)}'
    try:
        response = requests.get(url, auth=auth, timeout=5)
        response.raise_for_status()
        users = parse_gerrit_response(response)
        logging.info(f"Search users query '{query}' returned: {users}")
        return [user.get('username', user.get('email', user.get('name', ''))) for user in users if user.get('username') or user.get('email')]
    except (requests.RequestException, json.JSONDecodeError) as e:
        logging.error(f"Failed to search users for query '{query}': {e}")
        return []

def fetch_changes(base_url, auth, subject, branch, owner, topic, bspa, hashtags, open_only, use_subject, use_branch, use_owner, use_topic, use_bspa, use_hashtags):
    """Fetch all changes matching the selected filters with pagination."""
    query_parts = []
    if use_subject and subject:
        query_parts.append(f'message:"{urllib.parse.quote(subject)}"')
    if use_branch and branch:
        query_parts.append(f'branch:{branch}')
    if use_owner and owner:
        query_parts.append(f'from:{owner}')
    if use_topic and topic:
        query_parts.append(f'topic:{topic}')
    if use_bspa and bspa:
        query_parts.append(f'change:{bspa}')
    if use_hashtags and hashtags:
        for hashtag in hashtags.split(','):
            if hashtag.strip():
                query_parts.append(f'hashtag:{hashtag.strip()}')
    if open_only:
        query_parts.append('status:open')
    query = ' '.join(query_parts)
    if not query:
        logging.error("No filters selected or provided.")
        return []

    all_changes = []
    url = f'{base_url}/a/changes/'
    start = 0
    n = 100
    params = {'q': query, 'start': start, 'n': n, 'o': ['CURRENT_REVISION', 'DETAILED_LABELS', 'DETAILED_ACCOUNTS']}

    while True:
        params['start'] = start
        try:
            response = requests.get(url, params=params, auth=auth, timeout=10)
            response.raise_for_status()
            changes = parse_gerrit_response(response)
            if not changes:
                break
            all_changes.extend(changes)
            start += n
        except (requests.RequestException, json.JSONDecodeError) as e:
            logging.error(f"Failed to fetch changes: {e}")
            break

    for idx, change in enumerate(all_changes, 1):
        change['index'] = idx
    logging.info(f"Found {len(all_changes)} changes matching query: {query}")
    return all_changes

def fetch_patch_content(base_url, auth, change):
    """Fetch the content (files and diffs) of a specific patch."""
    change_id = change['_number']
    revision_id = change['revisions'][change['current_revision']]['_number']
    url = f'{base_url}/a/changes/{change_id}/revisions/{revision_id}/files'
    try:
        response = requests.get(url, auth=auth, timeout=10)
        response.raise_for_status()
        files = parse_gerrit_response(response)
        content = []
        for file_path, file_info in files.items():
            if file_path == '/COMMIT_MSG':
                continue
            diff_url = f'{base_url}/a/changes/{change_id}/revisions/{revision_id}/files/{urllib.parse.quote(file_path, safe="")}/diff'
            diff_response = requests.get(diff_url, auth=auth, timeout=10)
            diff_response.raise_for_status()
            diff_data = parse_gerrit_response(diff_response)
            content.append(f"File: {file_path}\nDiff:\n{diff_data.get('content', 'No diff available')}\n{'-'*50}\n")
        return True, ''.join(content)
    except (requests.RequestException, json.JSONDecodeError) as e:
        logging.error(f"Failed to fetch patch content for change {change_id}: {e}")
        return False, f"Failed to fetch patch content: {str(e)}"

def apply_code_review(base_url, auth, change, vote_options):
    """Apply votes based on user-selected options and optionally submit for change."""
    change_id = change['_number']
    status = change.get('status', 'UNKNOWN')
    if status != 'NEW':
        return False, f"Skipped: Change not open (Status: {status})"

    try:
        revision_id = change['revisions'][change['current_revision']]['_number']
    except (KeyError, TypeError) as e:
        logging.error(f"Failed to get revision ID for change {change_id}: {e}")
        return False, "Failed: Revision ID error"

    labels = {}
    if vote_options['code_review'] != 0:
        labels['Code-Review'] = vote_options['code_review']
    if vote_options['verified'] != '':
        labels['Verified'] = vote_options['verified']
    if vote_options['static_analysis'] != 0:
        labels['Static-Analysis'] = vote_options['static_analysis']
    if vote_options['ci_verified'] != 0:
        labels['CI-Verified'] = vote_options['ci_verified']
    if vote_options['plus_two'] and vote_options['code_review'] == 2:
        labels['Code-Review'] = 2

    if not labels:
        return False, "Skipped: No votes selected"

    review_url = f'{base_url}/a/changes/{change_id}/revisions/{revision_id}/review'
    review_data = {
        'labels': labels,
        'message': f"Auto-approved by GUI script with {', '.join(f'{k} {v}' for k, v in labels.items())}"
    }

    try:
        response = requests.post(review_url, json=review_data, auth=auth, timeout=10)
        response.raise_for_status()
        logging.info(f"Applied votes {labels} for change {change_id}")
        vote_success = True
        vote_message = f"Success: Applied {', '.join(f'{k} {v}' for k, v in labels.items())}"
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 403:
            return False, "Failed: Permission denied"
        return False, f"Failed: HTTP error {e.response.status_code}"
    except requests.RequestException as e:
        return False, f"Failed: {str(e)}"

    submit_success = False
    submit_message = ""
    if vote_success and vote_options['submit'] and vote_options['plus_two']:
        submit_url = f'{base_url}/a/changes/{change_id}/submit'
        submit_data = {'wait_for_merge': True}
        try:
            response = requests.post(submit_url, json=submit_data, auth=auth, timeout=10)
            response.raise_for_status()
            logging.info(f"Submitted change {change_id} for merge")
            submit_success = True
            submit_message = "Submitted for merge"
        except requests.exceptions.HTTPError as e:
            submit_message = f"Failed to submit: HTTP error {e.response.status_code}"
        except requests.RequestException as e:
            submit_message = f"Failed to submit: {str(e)}"

    final_message = vote_message
    if submit_message:
        final_message += f"; {submit_message}"
    return vote_success, final_message

def perform_gerrit_action(base_url, auth, change, action):
    """Perform additional Gerrit actions (Rebase, Abandon, Private)."""
    change_id = change['_number']
    try:
        revision_id = change['revisions'][change['current_revision']]['_number']
    except (KeyError, TypeError) as e:
        logging.error(f"Failed to get revision ID for change {change_id}: {e}")
        return False, "Failed: Revision ID error"

    if action == 'rebase':
        url = f'{base_url}/a/changes/{change_id}/rebase'
        data = {}
    elif action == 'abandon':
        url = f'{base_url}/a/changes/{change_id}/abandon'
        data = {'message': 'Abandoned by GUI script'}
    elif action == 'private':
        url = f'{base_url}/a/changes/{change_id}/private'
        data = {}
    else:
        return False, "Invalid action"

    try:
        response = requests.post(url, json=data, auth=auth, timeout=10)
        response.raise_for_status()
        logging.info(f"Performed {action} on change {change_id}")
        return True, f"Success: {action.capitalize()} performed"
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 403:
            return False, "Failed: Permission denied"
        return False, f"Failed: HTTP error {e.response.status_code}"
    except requests.RequestException as e:
        return False, f"Failed: {str(e)}"

def add_reviewers_cc(base_url, auth, change, reviewers, ccs):
    """Add reviewers and CC to a change, sending individual API requests."""
    change_id = change['_number']
    try:
        revision_id = change['revisions'][change['current_revision']]['_number']
    except (KeyError, TypeError) as e:
        logging.error(f"Failed to get revision ID for change {change_id}: {e}")
        return False, "Failed: Revision ID error"

    url = f'{base_url}/a/changes/{change_id}/reviewers'
    results = []
    success = True

    # Add reviewers one at a time
    for reviewer in reviewers.split(','):
        reviewer = reviewer.strip()
        if not reviewer:
            continue
        data = {'reviewer': reviewer}
        try:
            response = requests.post(url, json=data, auth=auth, timeout=10)
            response.raise_for_status()
            logging.info(f"Added reviewer '{reviewer}' to change {change_id}")
            results.append(f"Added reviewer '{reviewer}'")
        except requests.exceptions.HTTPError as e:
            logging.error(f"Failed to add reviewer '{reviewer}' to change {change_id}: HTTP {e.response.status_code}")
            success = False
            if e.response.status_code == 400:
                try:
                    error_details = parse_gerrit_response(e.response)
                    error_msg = error_details.get('error_message', 'Invalid reviewer')
                    results.append(f"Failed to add reviewer '{reviewer}': {error_msg}")
                except json.JSONDecodeError:
                    results.append(f"Failed to add reviewer '{reviewer}': HTTP 400 - Bad request")
            elif e.response.status_code == 403:
                results.append(f"Failed to add reviewer '{reviewer}': Permission denied")
            else:
                results.append(f"Failed to add reviewer '{reviewer}': HTTP error {e.response.status_code}")
        except requests.RequestException as e:
            logging.error(f"Failed to add reviewer '{reviewer}' to change {change_id}: {e}")
            success = False
            results.append(f"Failed to add reviewer '{reviewer}': {str(e)}")

    # Add CCs one at a time
    for cc in ccs.split(','):
        cc = cc.strip()
        if not cc:
            continue
        data = {'reviewer': cc, 'state': 'CC'}
        try:
            response = requests.post(url, json=data, auth=auth, timeout=10)
            response.raise_for_status()
            logging.info(f"Added CC '{cc}' to change {change_id}")
            results.append(f"Added CC '{cc}'")
        except requests.exceptions.HTTPError as e:
            logging.error(f"Failed to add CC '{cc}' to change {change_id}: HTTP {e.response.status_code}")
            success = False
            if e.response.status_code == 400:
                try:
                    error_details = parse_gerrit_response(e.response)
                    error_msg = error_details.get('error_message', 'Invalid CC')
                    results.append(f"Failed to add CC '{cc}': {error_msg}")
                except json.JSONDecodeError:
                    results.append(f"Failed to add CC '{cc}': HTTP 400 - Bad request")
            elif e.response.status_code == 403:
                results.append(f"Failed to add CC '{cc}': Permission denied")
            else:
                results.append(f"Failed to add CC '{cc}': HTTP error {e.response.status_code}")
        except requests.RequestException as e:
            logging.error(f"Failed to add CC '{cc}' to change {change_id}: {e}")
            success = False
            results.append(f"Failed to add CC '{cc}': {str(e)}")

    if not results:
        return False, "Skipped: No reviewers or CCs provided"

    return success, "; ".join(results)

def add_hashtags(base_url, auth, change, hashtags):
    """Add hashtags to a change."""
    change_id = change['_number']
    url = f'{base_url}/a/changes/{change_id}/hashtags'
    data = {'add': [tag.strip() for tag in hashtags.split(',') if tag.strip()]}

    if not data['add']:
        return False, "Skipped: No hashtags provided"

    try:
        response = requests.post(url, json=data, auth=auth, timeout=10)
        response.raise_for_status()
        logging.info(f"Added hashtags {data['add']} to change {change_id}")
        return True, f"Success: Added hashtags {', '.join(data['add'])}"
    except requests.exceptions.HTTPError as e:
        logging.error(f"Failed to add hashtags to change {change_id}: {e}")
        if e.response.status_code == 403:
            return False, "Failed: Permission denied"
        return False, f"Failed: HTTP error {e.response.status_code}"
    except requests.RequestException as e:
        logging.error(f"Failed to add hashtags to change {change_id}: {e}")
        return False, f"Failed: {str(e)}"

def clone_repository(base_url, auth, project, local_path):
    """Clone a Gerrit repository to a local path."""
    clone_url = f'{base_url}/{urllib.parse.quote(project)}'
    try:
        username, password = auth
        clone_cmd = ['git', 'clone', f'https://{username}:{password}@{clone_url.lstrip("https://")}', local_path]
        result = subprocess.run(clone_cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            logging.info(f"Cloned repository {project} to {local_path}")
            return True, f"Success: Cloned {project} to {local_path}"
        else:
            logging.error(f"Failed to clone repository {project}: {result.stderr}")
            return False, f"Failed: {result.stderr}"
    except subprocess.SubprocessError as e:
        logging.error(f"Failed to clone repository {project}: {e}")
        return False, f"Failed: {str(e)}"

def push_changes_to_gerrit(repo_path, branch, commit_message, change_id=None):
    """Push changes to Gerrit with optional Change-Id for amending existing changes."""
    try:
        os.chdir(repo_path)
        subprocess.run(['git', 'add', '.'], check=True, capture_output=True, text=True)
        commit_cmd = ['git', 'commit', '-m', commit_message]
        if change_id:
            commit_cmd[-1] += f'\nChange-Id: {change_id}'
        result = subprocess.run(commit_cmd, check=True, capture_output=True, text=True)
        push_cmd = ['git', 'push', 'origin', f'HEAD:refs/for/{branch}']
        result = subprocess.run(push_cmd, check=True, capture_output=True, text=True)
        logging.info(f"Pushed changes to Gerrit: {result.stdout}")
        return True, f"Success: Pushed changes to {branch}"
    except subprocess.CalledProcessError as e:
        logging.error(f"Failed to push changes: {e.stderr}")
        return False, f"Failed: {e.stderr}"
    except OSError as e:
        logging.error(f"Failed to access repository: {e}")
        return False, f"Failed: {str(e)}"

def save_parameters(subject, branch, owner, topic, bspa, hashtags, num_changes, open_only, use_subject, use_branch, use_owner, use_topic, use_bspa, use_hashtags):
    """Save query parameters to file."""
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    params_output = (f"Timestamp: {timestamp}\n"
                     f"Message: {subject}\n"
                     f"Branch: {branch}\n"
                     f"Owner: {owner}\n"
                     f"Topic: {topic}\n"
                     f"BSPA: {bspa}\n"
                     f"Hashtags: {hashtags}\n"
                     f"Open Only: {open_only}\n"
                     f"Filters Used: Subject={use_subject}, Branch={use_branch}, Owner={use_owner}, Topic={use_topic}, BSPA={use_bspa}, Hashtags={use_hashtags}\n"
                     f"Number of changes: {num_changes}\n"
                     f"{'-'*50}\n")
    try:
        with open('filtered_params.txt', 'a') as f:
            f.write(params_output)
        logging.info("Saved parameters to filtered_params.txt")
    except IOError as e:
        logging.error(f"Failed to save parameters to file: {e}")

class GerritReviewGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Zebra's Custom CI/CD Tool")
        self.root.geometry("1200x800")  # Increased size for better layout
        self.root.minsize(1000, 600)  # Minimum size for responsiveness
        self.changes = []
        self.base_url = None
        self.auth = None
        self.vote_results = []
        self.debounce_timer = None
        self.setup_gui()
        self.bind_mouse_scroll()
        self.set_windows_username()
        self.set_default_url()
        self.set_default_password()

    def set_windows_username(self):
        """Fetch the Windows system username, convert to lowercase, and populate the username_entry field."""
        if platform.system() == "Windows":
            try:
                username = getpass.getuser().lower()
                self.username_entry.delete(0, tk.END)
                self.username_entry.insert(0, username)
                logging.info(f"Automatically set username to: {username}")
                save_preferences(username, self.password_entry.get(), '')
            except Exception as e:
                logging.error(f"Failed to fetch Windows username: {e}")
                self.update_status(f"Error: Could not fetch username - {str(e)}")
        else:
            logging.info("Not a Windows system, skipping username fetch")

    def set_default_url(self):
        """Set the most frequently used Gerrit URL in the url_entry field."""
        default_url = get_most_frequent_url()
        if default_url:
            self.url_entry.delete(0, tk.END)
            self.url_entry.insert(0, default_url)
            logging.info(f"Set default Gerrit URL to: {default_url}")

    def set_default_password(self):
        """Set the saved password in the password_entry field."""
        preferences = load_preferences()
        password = preferences.get('password', '')
        if password:
            self.password_entry.delete(0, tk.END)
            self.password_entry.insert(0, password)
            logging.info("Set saved password in password field")

    def prompt_save_password(self, password):
        """Prompt user to save the HTTP password."""
        if messagebox.askyesno("Save Password", "Would you like to save this HTTP password?"):
            username = self.username_entry.get().lower()
            url = self.url_entry.get().rstrip('/')
            save_preferences(username, password, url)
            logging.info("User chose to save HTTP password")
        else:
            logging.info("User declined to save HTTP password")

    def bind_mouse_scroll(self):
        """Enable mouse wheel scrolling for the main canvas."""
        def on_mouse_wheel(event):
            if platform.system() == "Windows":
                self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            elif platform.system() == "Darwin":
                self.canvas.yview_scroll(int(-1 * event.delta), "units")
            else:
                if event.num == 4:
                    self.canvas.yview_scroll(-1, "units")
                elif event.num == 5:
                    self.canvas.yview_scroll(1, "units")

        self.mouse_wheel_bindings = []
        if platform.system() == "Linux":
            self.canvas.bind_all("<Button-4>", on_mouse_wheel)
            self.canvas.bind_all("<Button-5>", on_mouse_wheel)
            self.mouse_wheel_bindings.extend([("<Button-4>", on_mouse_wheel), ("<Button-5>", on_mouse_wheel)])
        else:
            self.canvas.bind_all("<MouseWheel>", on_mouse_wheel)
            self.mouse_wheel_bindings.append(("<MouseWheel>", on_mouse_wheel))

    def unbind_mouse_scroll(self):
        """Unbind mouse wheel scroll events from the main canvas."""
        for event, handler in self.mouse_wheel_bindings:
            self.canvas.unbind_all(event)
        self.mouse_wheel_bindings = []

    def setup_gui(self):
        """Set up the GUI layout with notebook tabs and optimized design."""
        # Configure style for consistent look
        style = ttk.Style()
        style.theme_use('clam')  # Modern theme
        style.configure('TLabel', font=('Helvetica', 10), padding=5)
        style.configure('TButton', font=('Helvetica', 10), padding=10)
        style.configure('TCheckbutton', font=('Helvetica', 10))
        style.configure('TEntry', font=('Helvetica', 10))
        style.configure('TCombobox', font=('Helvetica', 10))
        style.configure('TLabelFrame', font=('Helvetica', 12, 'bold'), padding=10)

        # Create Notebook
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)

        # Create tabs
        self.gerrit_frame = ttk.Frame(self.notebook)
        self.git_frame = ttk.Frame(self.notebook)
        self.artifactory_frame = ttk.Frame(self.notebook)
        self.jenkins_frame = ttk.Frame(self.notebook)

        self.notebook.add(self.gerrit_frame, text="Gerrit")
        self.notebook.add(self.git_frame, text="Git")
        self.notebook.add(self.artifactory_frame, text="Artifactory")
        self.notebook.add(self.jenkins_frame, text="Jenkins")

        # Main container for Gerrit tab
        main_container = ttk.Frame(self.gerrit_frame)
        main_container.pack(fill="both", expand=True, padx=10, pady=10)
        main_container.columnconfigure(0, weight=1, minsize=400)  # Ensure left side has enough space
        main_container.columnconfigure(1, weight=2)  # Right side flexes to take remaining space
        main_container.rowconfigure(0, weight=1)

        # Left side: Input and controls
        left_frame = ttk.Frame(main_container)
        left_frame.grid(row=0, column=0, sticky=(tk.N, tk.S, tk.W, tk.E), padx=(0, 10))
        left_frame.columnconfigure(0, weight=1)
        left_frame.rowconfigure(0, weight=1)

        # Canvas for scrollable left content
        self.canvas = tk.Canvas(left_frame, width=700)  # Set a minimum width for left content
        self.scrollbar = ttk.Scrollbar(left_frame, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = ttk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw", width=700)  # Ensure content isn't chopped
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        # Input Frame
        input_frame = ttk.LabelFrame(self.scrollable_frame, text="Gerrit Connection", padding="10")
        input_frame.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=5)
        input_frame.columnconfigure(1, weight=1)

        ttk.Label(input_frame, text="Username:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.username_entry = ttk.Entry(input_frame)
        self.username_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        ttk.Label(input_frame, text="HTTP Password:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.password_entry = ttk.Entry(input_frame, show="*")
        self.password_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)
        self.password_entry.bind('<FocusOut>', self.on_password_entry)

        ttk.Label(input_frame, text="Gerrit URL:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=5)
        self.url_entry = ttk.Entry(input_frame)
        self.url_entry.grid(row=2, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        # Filter Selection (Improved Layout)
        filter_frame = ttk.LabelFrame(self.scrollable_frame, text="Filter Options", padding="10")
        filter_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)
        filter_frame.columnconfigure(1, weight=1)

        # Define filter configurations with explicit variable names
        filters = [
            ("Subject", "use_subject_var", "subject_entry"),
            ("Branch", "use_branch_var", "branch_entry"),
            ("Owner", "use_owner_var", "owner_entry"),
            ("Topic", "use_topic_var", "topic_entry"),
            ("BSPA Number", "use_bspa_var", "bspa_entry"),
            ("Hashtags (comma-separated)", "use_hashtags_var", "hashtags_entry"),
        ]

        # Initialize filters with explicit variable names
        for idx, (label, var_name, entry_name) in enumerate(filters):
            var = tk.BooleanVar(value=(idx < 3))  # Default to True for Subject, Branch, Owner
            checkbutton = ttk.Checkbutton(filter_frame, text=label, variable=var)
            checkbutton.grid(row=idx, column=0, sticky=tk.W, padx=(5, 2), pady=2)
            entry = ttk.Entry(filter_frame)
            entry.grid(row=idx, column=1, sticky=(tk.W, tk.E), padx=(2, 5), pady=2)
            setattr(self, var_name, var)  # Store BooleanVar with explicit name
            setattr(self, entry_name, entry)  # Store Entry widget

        # Status Filter
        self.open_only_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(filter_frame, text="Open Changes Only", variable=self.open_only_var).grid(row=len(filters), column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)

        # Voting & Push Changes Frame
        vote_frame = ttk.LabelFrame(self.scrollable_frame, text="Voting & Push Changes", padding="10")
        vote_frame.grid(row=2, column=0, sticky=(tk.W, tk.E), pady=5)
        vote_frame.columnconfigure(1, weight=1)

        ttk.Label(vote_frame, text="Code-Review:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.code_review_var = tk.StringVar(value="0")
        ttk.Combobox(vote_frame, textvariable=self.code_review_var, values=["0", "1", "2", "-1", "-2"]).grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        ttk.Label(vote_frame, text="Verified:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.verified_var = tk.StringVar(value="0")
        ttk.Combobox(vote_frame, textvariable=self.verified_var, values=["0", "1", "-1"]).grid(row=1, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        ttk.Label(vote_frame, text="Static-Analysis:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=5)
        self.static_analysis_var = tk.StringVar(value="0")
        ttk.Combobox(vote_frame, textvariable=self.static_analysis_var, values=["0", "1", "-1"]).grid(row=2, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        ttk.Label(vote_frame, text="CI-Verified:").grid(row=3, column=0, sticky=tk.W, padx=5, pady=5)
        self.ci_verified_var = tk.StringVar(value="0")
        ttk.Combobox(vote_frame, textvariable=self.ci_verified_var, values=["0", "1", "-1"]).grid(row=3, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        self.plus_two_var = tk.BooleanVar()
        ttk.Checkbutton(vote_frame, text="Apply +2 (if Code-Review is +2)", variable=self.plus_two_var).grid(row=4, column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)

        self.submit_var = tk.BooleanVar()
        ttk.Checkbutton(vote_frame, text="Submit for Merge (if +2 applied)", variable=self.submit_var).grid(row=5, column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)

        # Buttons
        button_frame = ttk.Frame(self.scrollable_frame)
        button_frame.grid(row=3, column=0, sticky=(tk.W, tk.E), pady=10)
        button_frame.columnconfigure((0, 1, 2), weight=1)

        ttk.Button(button_frame, text="Test Connection", command=self.test_connection_thread).grid(row=0, column=0, padx=5, pady=5, sticky=(tk.W, tk.E))
        ttk.Button(button_frame, text="Fetch Changes", command=self.fetch_changes_thread).grid(row=0, column=1, padx=5, pady=5, sticky=(tk.W, tk.E))
        ttk.Button(button_frame, text="Apply Votes", command=self.apply_votes_thread).grid(row=0, column=2, padx=5, pady=5, sticky=(tk.W, tk.E))

        # Additional Actions Frame
        action_frame = ttk.LabelFrame(self.scrollable_frame, text="Additional Actions", padding="10")
        action_frame.grid(row=4, column=0, sticky=(tk.W, tk.E), pady=5)
        action_frame.columnconfigure((1, 2), weight=1)

        ttk.Label(action_frame, text="Select Change:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.change_selection_var = tk.StringVar(value="Single")
        self.change_selection_combobox = ttk.Combobox(action_frame, textvariable=self.change_selection_var, values=["Single", "All Filtered Changes"])
        self.change_selection_combobox.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)
        self.change_index_var = tk.StringVar()
        self.change_index_entry = ttk.Entry(action_frame, textvariable=self.change_index_var)
        self.change_index_entry.grid(row=0, column=2, sticky=(tk.W, tk.E), padx=5, pady=5)
        self.change_index_entry.config(state='normal')
        self.view_patch_button = ttk.Button(action_frame, text="View Patch Content", command=self.view_patch_content_thread, state='normal')
        self.view_patch_button.grid(row=1, column=0, padx=5, pady=5, sticky=(tk.W, tk.E))

        def update_entry_and_button_state(*args):
            if self.change_selection_var.get() == "Single":
                self.change_index_entry.config(state='normal')
                self.view_patch_button.config(state='normal')
            else:
                self.change_index_entry.delete(0, tk.END)
                self.change_index_entry.config(state='disabled')
                self.view_patch_button.config(state='disabled')

        self.change_selection_var.trace('w', update_entry_and_button_state)

        ttk.Button(action_frame, text="Rebase Change", command=lambda: self.perform_action_thread('rebase')).grid(row=1, column=1, padx=5, pady=5, sticky=(tk.W, tk.E))
        ttk.Button(action_frame, text="Abandon Change", command=lambda: self.perform_action_thread('abandon')).grid(row=1, column=2, padx=5, pady=5, sticky=(tk.W, tk.E))
        ttk.Button(action_frame, text="Set Private", command=lambda: self.perform_action_thread('private')).grid(row=1, column=3, padx=5, pady=5, sticky=(tk.W, tk.E))
        ttk.Button(action_frame, text="Add Reviewers/CC", command=self.add_reviewers_cc_dialog).grid(row=2, column=0, padx=5, pady=5, sticky=(tk.W, tk.E))
        ttk.Button(action_frame, text="Add Hashtags", command=self.add_hashtags_dialog).grid(row=2, column=1, padx=5, pady=5, sticky=(tk.W, tk.E))

        # Clone Repository Frame
        clone_frame = ttk.LabelFrame(self.scrollable_frame, text="Clone Repository", padding="10")
        clone_frame.grid(row=5, column=0, sticky=(tk.W, tk.E), pady=5)
        clone_frame.columnconfigure(1, weight=1)

        ttk.Label(clone_frame, text="Project Name:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.project_entry = ttk.Entry(clone_frame)
        self.project_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        ttk.Label(clone_frame, text="Local Path:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.local_path_entry = ttk.Entry(clone_frame)
        self.local_path_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)

        ttk.Button(clone_frame, text="Clone Repository", command=self.clone_repository_thread).grid(row=2, column=0, columnspan=2, padx=5, pady=5, sticky=(tk.W, tk.E))

        # Right side: Patch count, changes, and results
        right_frame = ttk.Frame(main_container)
        right_frame.grid(row=0, column=1, sticky=(tk.N, tk.S, tk.W, tk.E))
        right_frame.columnconfigure(0, weight=1)
        right_frame.rowconfigure(1, weight=2)
        right_frame.rowconfigure(2, weight=1)

        # Patch Count Label
        self.patch_count_label = ttk.Label(right_frame, text="Filtered Patches: 0")
        self.patch_count_label.grid(row=0, column=0, sticky=tk.W, padx=10, pady=5)

        # Changes Display
        self.changes_text = scrolledtext.ScrolledText(right_frame, wrap=tk.WORD, height=10, font=('Helvetica', 10))
        self.changes_text.grid(row=1, column=0, padx=10, pady=5, sticky=(tk.W, tk.E, tk.N, tk.S))

        # Vote/Action Results Display
        self.results_text = scrolledtext.ScrolledText(right_frame, wrap=tk.WORD, height=6, font=('Helvetica', 10))
        self.results_text.grid(row=2, column=0, padx=10, pady=5, sticky=(tk.W, tk.E, tk.N, tk.S))

        # Status Label
        self.status_label = ttk.Label(right_frame, text="Ready")
        self.status_label.grid(row=3, column=0, sticky=tk.W, padx=10, pady=5)

    def on_password_entry(self, event):
        """Handle password entry focus out event to prompt for saving."""
        password = self.password_entry.get()
        if password and not load_preferences().get('password'):
            self.prompt_save_password(password)

    def update_status(self, message):
        """Update the status label."""
        self.status_label.config(text=message)
        self.canvas.update_idletasks()

    def update_patch_count(self):
        """Update the patch count label."""
        self.patch_count_label.config(text=f"Filtered Patches: {len(self.changes)}")
        self.canvas.update_idletasks()

    def display_changes(self):
        """Display fetched changes in the text area with indexing."""
        self.changes_text.delete(1.0, tk.END)
        if not self.changes:
            self.changes_text.insert(tk.END, "No changes found.")
        else:
            for change in self.changes:
                # Safely extract owner information
                owner = change.get('owner', {})
                owner_name = owner.get('name', 'N/A')
                owner_email = owner.get('email', 'N/A')
                owner_username = owner.get('username', 'N/A')
                owner_display = owner_name if owner_name != 'N/A' else (owner_username if owner_username != 'N/A' else owner_email)

                change_info = (f"Index: {change['index']}\n"
                               f"Change ID: {change['_number']}\n"
                               f"Subject: {change.get('subject', 'N/A')}\n"
                               f"Branch: {change.get('branch', 'N/A')}\n"
                               f"Owner: {owner_display}\n"
                               f"Topic: {change.get('topic', 'N/A')}\n"
                               f"Hashtags: {', '.join(change.get('hashtags', [])) or 'N/A'}\n"
                               f"Status: {change.get('status', 'N/A')}\n"
                               f"{'-'*50}\n")
                self.changes_text.insert(tk.END, change_info)
        self.canvas.update_idletasks()

    def display_results(self, results):
        """Display results in the results text area."""
        self.results_text.delete(1.0, tk.END)
        if not results:
            self.results_text.insert(tk.END, "No results.")
        else:
            for change_id, message in results:
                result_info = f"Change ID: {change_id} - {message}\n{'-'*50}\n"
                self.results_text.insert(tk.END, result_info)
        self.canvas.update_idletasks()

    def get_selected_changes(self):
        """Return the list of changes based on user selection (single or all)."""
        if self.change_selection_var.get() == "Single":
            change_index = self.change_index_var.get()
            try:
                index = int(change_index) - 1
                if index < 0 or index >= len(self.changes):
                    raise ValueError("Invalid index")
                return [self.changes[index]]
            except (ValueError, IndexError):
                messagebox.showerror("Error", "Invalid change index.")
                self.update_status("Error: Invalid change index")
                return []
        else:
            return self.changes

    def test_connection_thread(self):
        Thread(target=self.test_connection).start()

    def test_connection(self):
        self.update_status("Testing connection...")
        username = self.username_entry.get().lower()
        password = self.password_entry.get()
        self.base_url = self.url_entry.get().rstrip('/')
        if not all([username, password, self.base_url]):
            messagebox.showerror("Error", "Username, password, and Gerrit URL are required.")
            self.update_status("Error: Required fields missing")
            return
        self.auth = (username, password)
        success, message = check_server_connection(self.base_url, self.auth)
        if success:
            save_preferences(username, password, self.base_url)
            messagebox.showinfo("Success", "Successfully connected to Gerrit server.")
            self.update_status("Connection successful")
        else:
            messagebox.showerror("Error", f"Failed to connect to Gerrit server: {message}")
            self.update_status(f"Connection failed: {message}")

    def fetch_changes_thread(self):
        Thread(target=self.fetch_changes).start()

    def fetch_changes(self):
        self.update_status("Fetching changes...")
        self.changes_text.delete(1.0, tk.END)
        self.results_text.delete(1.0, tk.END)
        username = self.username_entry.get().lower()
        password = self.password_entry.get()
        self.base_url = self.url_entry.get().rstrip('/')
        subject = self.subject_entry.get()
        branch = self.branch_entry.get()
        owner = self.owner_entry.get()
        topic = self.topic_entry.get()
        bspa = self.bspa_entry.get()
        hashtags = self.hashtags_entry.get()
        open_only = self.open_only_var.get()
        use_subject = self.use_subject_var.get()
        use_branch = self.use_branch_var.get()
        use_owner = self.use_owner_var.get()
        use_topic = self.use_topic_var.get()
        use_bspa = self.use_bspa_var.get()
        use_hashtags = self.use_hashtags_var.get()

        if not all([username, password, self.base_url]):
            messagebox.showerror("Error", "Username, password, and Gerrit URL are required.")
            self.update_status("Error: Required fields missing")
            return
        if not any([use_subject and subject, use_branch and branch, use_owner and owner, use_topic and topic, use_bspa and bspa, use_hashtags and hashtags]):
            messagebox.showerror("Error", "At least one filter must be selected and provided.")
            self.update_status("Error: At least one filter required")
            return

        self.auth = (username, password)
        success, message = check_server_connection(self.base_url, self.auth)
        if not success:
            messagebox.showerror("Error", f"Failed to connect to Gerrit server: {message}")
            self.update_status(f"Error: {message}")
            return

        self.changes = fetch_changes(self.base_url, self.auth, subject, branch, owner, topic, bspa, hashtags, open_only, use_subject, use_branch, use_owner, use_topic, use_bspa, use_hashtags)
        save_parameters(subject, branch, owner, topic, bspa, hashtags, len(self.changes), open_only, use_subject, use_branch, use_owner, use_topic, use_bspa, use_hashtags)
        save_preferences(username, password, self.base_url)
        self.display_changes()
        self.update_patch_count()
        self.update_status(f"Found {len(self.changes)} changes")

    def view_patch_content_thread(self):
        Thread(target=self.view_patch_content).start()

    def view_patch_content(self):
        selected_changes = self.get_selected_changes()
        if not selected_changes:
            return

        self.update_status("Fetching patch content...")
        for change in selected_changes:
            success, content = fetch_patch_content(self.base_url, self.auth, change)
            if success:
                patch_window = Toplevel(self.root)
                patch_window.title(f"Patch Content: Change ID {change['_number']}")
                patch_window.geometry("800x600")
                patch_window.minsize(600, 400)
                text_area = scrolledtext.ScrolledText(patch_window, wrap=tk.WORD, height=30, font=('Helvetica', 10))
                text_area.pack(fill="both", expand=True, padx=10, pady=10)
                text_area.insert(tk.END, content)
                text_area.config(state='disabled')
                self.update_status("Patch content displayed")
            else:
                messagebox.showerror("Error", content)
                self.update_status(f"Error: {content}")
                break

    def perform_action_thread(self, action):
        Thread(target=self.perform_action, args=(action,)).start()

    def perform_action(self, action):
        selected_changes = self.get_selected_changes()
        if not selected_changes:
            return

        self.update_status(f"Performing {action}...")
        results = []
        success_count = 0
        for change in selected_changes:
            success, message = perform_gerrit_action(self.base_url, self.auth, change, action)
            results.append((change['_number'], message))
            if success:
                success_count += 1

        self.display_results(results)
        if success_count == len(selected_changes):
            messagebox.showinfo("Success", f"{action.capitalize()} completed for {success_count}/{len(selected_changes)} changes")
            self.update_status(f"{action.capitalize()} completed")
        else:
            messagebox.showerror("Error", f"{action.capitalize()} failed for {len(selected_changes) - success_count}/{len(selected_changes)} changes")
            self.update_status(f"Error: {action.capitalize()} partially completed")

    def bind_dialog_mouse_scroll(self, canvas):
        """Enable mouse wheel scrolling for dialog canvas and return unbind function."""
        def on_mouse_wheel(event):
            if platform.system() == "Windows":
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            elif platform.system() == "Darwin":
                canvas.yview_scroll(int(-1 * event.delta), "units")
            else:
                if event.num == 4:
                    canvas.yview_scroll(-1, "units")
                elif event.num == 5:
                    canvas.yview_scroll(1, "units")

        dialog_bindings = []
        if platform.system() == "Linux":
            canvas.bind_all("<Button-4>", on_mouse_wheel)
            canvas.bind_all("<Button-5>", on_mouse_wheel)
            dialog_bindings.extend([("<Button-4>", on_mouse_wheel), ("<Button-5>", on_mouse_wheel)])
        else:
            canvas.bind_all("<MouseWheel>", on_mouse_wheel)
            dialog_bindings.append(("<MouseWheel>", on_mouse_wheel))

        def unbind_scroll():
            for event, handler in dialog_bindings:
                canvas.unbind_all(event)

        return unbind_scroll

    def add_reviewers_cc_dialog(self):
        """Open dialog to add reviewers and CCs with authentication check."""
        if not self.base_url or not self.auth:
            messagebox.showerror("Error", "Please test connection first to set Gerrit URL and authentication.")
            self.update_status("Error: Authentication not set")
            return

        self.unbind_mouse_scroll()

        dialog = Toplevel(self.root)
        dialog.title("Add Reviewers/CC")
        dialog.geometry("600x600")
        dialog.minsize(500, 400)

        # Center dialog relative to main window
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")

        canvas = tk.Canvas(dialog)
        scrollbar = ttk.Scrollbar(dialog, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        unbind_dialog_scroll = self.bind_dialog_mouse_scroll(canvas)

        def on_dialog_close():
            unbind_dialog_scroll()
            self.bind_mouse_scroll()
            dialog.destroy()

        dialog.protocol("WM_DELETE_WINDOW", on_dialog_close)

        self.selected_reviewers = []
        self.selected_ccs = []

        ttk.Label(scrollable_frame, text="Search Reviewers:").grid(row=0, column=0, sticky=tk.W, padx=10, pady=5)
        reviewers_frame = ttk.Frame(scrollable_frame)
        reviewers_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), padx=10, pady=5)
        reviewers_frame.columnconfigure(0, weight=1)
        self.reviewers_entry = ttk.Entry(reviewers_frame)
        self.reviewers_entry.pack(fill="x", side="top", pady=2)
        self.reviewers_listbox = tk.Listbox(reviewers_frame, height=5, exportselection=0, font=('Helvetica', 10))
        self.reviewers_listbox.pack(fill="x", side="top", pady=2)
        ttk.Button(reviewers_frame, text="Add Reviewer", command=self.add_reviewer).pack(pady=5)
        ttk.Label(scrollable_frame, text="Selected Reviewers:").grid(row=2, column=0, sticky=tk.W, padx=10, pady=5)
        self.reviewers_text = scrolledtext.ScrolledText(scrollable_frame, height=4, wrap=tk.WORD, font=('Helvetica', 10))
        self.reviewers_text.grid(row=3, column=0, sticky=(tk.W, tk.E), padx=10, pady=5)
        self.reviewers_text.config(state='disabled')

        ttk.Label(scrollable_frame, text="Search CCs:").grid(row=4, column=0, sticky=tk.W, padx=10, pady=5)
        ccs_frame = ttk.Frame(scrollable_frame)
        ccs_frame.grid(row=5, column=0, sticky=(tk.W, tk.E), padx=10, pady=5)
        ccs_frame.columnconfigure(0, weight=1)
        self.ccs_entry = ttk.Entry(ccs_frame)
        self.ccs_entry.pack(fill="x", side="top", pady=2)
        self.ccs_listbox = tk.Listbox(ccs_frame, height=5, exportselection=0, font=('Helvetica', 10))
        self.ccs_listbox.pack(fill="x", side="top", pady=2)
        ttk.Button(ccs_frame, text="Add CC", command=self.add_cc).pack(pady=5)
        ttk.Label(scrollable_frame, text="Selected CCs:").grid(row=6, column=0, sticky=tk.W, padx=10, pady=5)
        self.ccs_text = scrolledtext.ScrolledText(scrollable_frame, height=4, wrap=tk.WORD, font=('Helvetica', 10))
        self.ccs_text.grid(row=7, column=0, sticky=(tk.W, tk.E), padx=10, pady=5)
        self.ccs_text.config(state='disabled')

        ttk.Button(scrollable_frame, text="Submit", command=lambda: self.submit_reviewers_cc(dialog)).grid(row=8, column=0, pady=10, sticky=(tk.W, tk.E))

        self.reviewers_entry.bind('<KeyRelease>', lambda e: self.debounce_search(self.reviewers_entry, self.reviewers_listbox))
        self.ccs_entry.bind('<KeyRelease>', lambda e: self.debounce_search(self.ccs_entry, self.ccs_listbox))

        dialog.focus_set()

    def submit_reviewers_cc(self, dialog):
        """Handle submission of reviewers and CCs with detailed error handling."""
        selected_changes = self.get_selected_changes()
        if not selected_changes:
            messagebox.showwarning("Warning", "No changes selected.")
            self.update_status("Error: No changes selected")
            dialog.destroy()
            return

        reviewers = ','.join(self.selected_reviewers)
        ccs = ','.join(self.selected_ccs)
        if not reviewers and not ccs:
            messagebox.showwarning("Warning", "No reviewers or CCs selected.")
            self.update_status("Error: No reviewers or CCs selected")
            dialog.destroy()
            return

        self.update_status("Adding reviewers/CC...")
        results = []
        success_count = 0
        for change in selected_changes:
            success, message = add_reviewers_cc(self.base_url, self.auth, change, reviewers, ccs)
            results.append((change['_number'], message))
            if success:
                success_count += 1

        self.display_results(results)
        if success_count == len(selected_changes):
            messagebox.showinfo("Success", f"Reviewers/CC added to {success_count}/{len(selected_changes)} changes")
            self.update_status("Reviewers/CC added")
        else:
            messagebox.showerror("Error", f"Reviewers/CC failed for {len(selected_changes) - success_count}/{len(selected_changes)} changes. Check logs for details.")
            self.update_status(f"Error: Reviewers/CC partially added")
        dialog.destroy()

    def add_reviewer(self):
        """Add selected reviewer to the list and update display."""
        selection = self.reviewers_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "No reviewer selected in the listbox.")
            return
        reviewer = self.reviewers_listbox.get(selection[0])
        logging.info(f"Adding reviewer: {reviewer}")
        if reviewer and reviewer not in self.selected_reviewers:
            self.selected_reviewers.append(reviewer)
            self.update_reviewers_display()
            self.reviewers_entry.delete(0, tk.END)
            self.reviewers_listbox.delete(0, tk.END)
        else:
            messagebox.showwarning("Warning", "Reviewer already added or invalid.")

    def add_cc(self):
        """Add selected CC to the list and update display."""
        selection = self.ccs_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "No CC selected in the listbox.")
            return
        cc = self.ccs_listbox.get(selection[0])
        logging.info(f"Adding CC: {cc}")
        if cc and cc not in self.selected_ccs:
            self.selected_ccs.append(cc)
            self.update_ccs_display()
            self.ccs_entry.delete(0, tk.END)
            self.ccs_listbox.delete(0, tk.END)
        else:
            messagebox.showwarning("Warning", "CC already added or invalid.")

    def update_reviewers_display(self):
        """Update the reviewers text area with selected reviewers."""
        self.reviewers_text.config(state='normal')
        self.reviewers_text.delete(1.0, tk.END)
        if self.selected_reviewers:
            self.reviewers_text.insert(tk.END, '\n'.join(self.selected_reviewers))
        else:
            self.reviewers_text.insert(tk.END, "No reviewers selected.")
        self.reviewers_text.config(state='disabled')

    def update_ccs_display(self):
        """Update the CCs text area with selected CCs."""
        self.ccs_text.config(state='normal')
        self.ccs_text.delete(1.0, tk.END)
        if self.selected_ccs:
            self.ccs_text.insert(tk.END, '\n'.join(self.selected_ccs))
        else:
            self.ccs_text.insert(tk.END, "No CCs selected.")
        self.ccs_text.config(state='disabled')

    def add_hashtags_dialog(self):
        self.unbind_mouse_scroll()

        dialog = Toplevel(self.root)
        dialog.title("Add Hashtags")
        dialog.geometry("400x200")
        dialog.minsize(350, 150)

        # Center dialog relative to main window
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")

        unbind_dialog_scroll = self.bind_dialog_mouse_scroll(dialog)

        def on_dialog_close():
            unbind_dialog_scroll()
            self.bind_mouse_scroll()
            dialog.destroy()

        dialog.protocol("WM_DELETE_WINDOW", on_dialog_close)

        ttk.Label(dialog, text="Hashtags (comma-separated):", font=('Helvetica', 10)).pack(pady=10, padx=10, anchor='w')
        hashtags_entry = ttk.Entry(dialog, font=('Helvetica', 10))
        hashtags_entry.pack(fill="x", padx=10, pady=5)

        def submit():
            selected_changes = self.get_selected_changes()
            if not selected_changes:
                dialog.destroy()
                return

            hashtags = hashtags_entry.get()
            if not hashtags.strip():
                messagebox.showwarning("Warning", "No hashtags provided.")
                self.update_status("Error: No hashtags provided")
                dialog.destroy()
                return

            self.update_status("Adding hashtags...")
            results = []
            success_count = 0
            for change in selected_changes:
                success, message = add_hashtags(self.base_url, self.auth, change, hashtags)
                results.append((change['_number'], message))
                if success:
                    success_count += 1

            self.display_results(results)
            if success_count == len(selected_changes):
                messagebox.showinfo("Success", f"Hashtags added to {success_count}/{len(selected_changes)} changes")
                self.update_status("Hashtags added")
            else:
                messagebox.showerror("Error", f"Hashtags failed for {len(selected_changes) - success_count}/{len(selected_changes)} changes")
                self.update_status(f"Error: Hashtags partially added")
            dialog.destroy()

        ttk.Button(dialog, text="Submit", command=submit).pack(pady=10, padx=10, fill='x')
        dialog.focus_set()

    def clone_repository_thread(self):
        Thread(target=self.clone_repository).start()

    def clone_repository(self):
        project = self.project_entry.get()
        local_path = self.local_path_entry.get()
        if not all([project, local_path, self.base_url, self.auth]):
            messagebox.showerror("Error", "Project name, local path, Gerrit URL, and authentication are required.")
            self.update_status("Error: Required fields missing")
            return

        self.update_status("Cloning repository...")
        success, message = clone_repository(self.base_url, self.auth, project, local_path)
        if success:
            messagebox.showinfo("Success", message)
            self.update_status("Repository cloned")
        else:
            messagebox.showerror("Error", message)
            self.update_status(f"Error: {message}")

    def push_changes_thread(self):
        Thread(target=self.push_changes).start()

    def push_changes(self):
        repo_path = self.project_entry.get()
        branch = self.branch_entry.get()
        commit_message = self.commit_message_entry.get()
        change_id = self.change_id_entry.get() or None

        if not all([repo_path, branch, commit_message]):
            messagebox.showerror("Error", "Local repository path, branch, and commit message are required.")
            self.update_status("Error: Required fields missing")
            return

        self.update_status("Pushing changes to Gerrit...")
        success, message = push_changes_to_gerrit(repo_path, branch, commit_message, change_id)
        if success:
            messagebox.showinfo("Success", message)
            self.update_status("Changes pushed")
        else:
            messagebox.showerror("Error", message)
            self.update_status(f"Error: {message}")

    def apply_votes_thread(self):
        Thread(target=self.apply_votes).start()

    def apply_votes(self):
        if not self.changes:
            messagebox.showwarning("Warning", "No changes to vote on.")
            self.update_status("No changes detected")
            return

        try:
            code_review = int(self.code_review_var.get())
            verified = int(self.verified_var.get())
            static_analysis = int(self.static_analysis_var.get())
            ci_verified = int(self.ci_verified_var.get())
            plus_two = self.plus_two_var.get()
            submit = self.submit_var.get()
        except ValueError:
            messagebox.showerror("Error", "Invalid vote values.")
            self.update_status("Error: Invalid vote values")
            return

        if submit and not plus_two:
            messagebox.showerror("Error", "Submit for merge requires +2 to be selected.")
            self.update_status("Error: Submit requires +2")
            return

        vote_options = {
            'code_review': code_review,
            'verified': verified,
            'static_analysis': static_analysis,
            'ci_verified': ci_verified,
            'plus_two': plus_two,
            'submit': submit
        }

        if submit:
            confirm = messagebox.askyesno("Confirm Submit", "Are you sure you want to submit changes for merge after applying +2?")
            if not confirm:
                self.update_status("Cancelled: Submit aborted")
                return

        self.update_status("Applying votes...")
        self.vote_results = []
        success_count = 0
        for change in self.changes:
            success, message = apply_code_review(self.base_url, self.auth, change, vote_options)
            self.vote_results.append((change['_number'], message))
            if success:
                success_count += 1

        self.display_results(self.vote_results)
        messagebox.showinfo("Result", f"Applied votes to {success_count}/{len(self.changes)} changes")
        self.update_status(f"Completed: {success_count}/{len(self.changes)} changes processed")

    def debounce_search(self, entry, listbox):
        """Debounce search to prevent excessive API calls."""
        query = entry.get()
        logging.info(f"Debounce search triggered with query: {query}")
        if self.debounce_timer:
            self.root.after_cancel(self.debounce_timer)
        self.debounce_timer = self.root.after(300, lambda: self.search_users_thread(query, listbox))

    def search_users_thread(self, query, listbox):
        if not query or not self.base_url or not self.auth:
            return
        users = search_users(self.base_url, self.auth, query)
        listbox.delete(0, tk.END)
        for user in users:
            listbox.insert(tk.END, user)

def main():
    setup_logging()
    root = tk.Tk()
    app = GerritReviewGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()