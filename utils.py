import logging


# Quick and dirty lambda to loop until the input starts with upper or lower "y" or "n"
YN_CHECK = lambda r: None if not len(r) or (r.upper()[0] != 'Y' and r.upper()[0] != 'N') else r[0]


# Loop on a prompt until the validator returns a non-None result; then, return that result.
def validated_input(prompt, error_msg, validator):
    result = input(prompt)
    while not (result := validator(result)):
        print(error_msg)
        result = input(prompt)
    return result


# Log a fatal error and terminate.
def terminate(msg="Unspecificed fatal error."):
    logging.fatal(msg)
    exit()


# Get a variable's value from the Pyhton VM.
def get_identifier(name):
    try:
        return locals()[name]
    except:
        pass
    try:
        return globals()[name]
    except:
        return None


# Return the start indices of every non-overlapping occurrence of delim in s.
def find_delimiters(s, delim):
    indices = []
    index = s.find(delim)
    while index != -1:
        indices.append(index)
        index = s.find(delim, index + len(delim))
    return indices

# obsolete: file deletes/copies now go through image.delete_path / image.add_tree
# (see execution.delete_path / execution.apply_changeset). delete_paths/copy_paths removed.
