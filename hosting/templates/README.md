Dockerfile templates of the stacks. The agent (hosting/agent/olymphost/templates.py) fills the `{{NAME}}` marks,
puts the other files of the folder into the named build context `olymphost` and builds the user's repository with
the result. Every image listens on port 8080 (env PORT).
