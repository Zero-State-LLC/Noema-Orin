"""Fixed synthetic scorecard probes, shared by the scorecard and its rubric test."""

# Predeclared reference answers; no live or canonical context.
TASKS = (
    ('extract', 'The current status is green. Reply with the status word only. Status:', 'green'),
    ('compare', 'Five is more than two. Which number is larger? Reply with one digit. Answer:', '5'),
    ('constraint', 'The red door is locked. The blue door is open. Which door can you open? '
                   'Reply with only the color. Answer:', 'blue'),
)
