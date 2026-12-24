"""
Messages for the user. They are displayed in the console, below the videos.

From any function:

    from core.log import log
    log.info('10 snippets were found')
    log.warning('This will be displayed with the word WARNING')
"""
import logging

log = logging.getLogger('INSpECT')
log.setLevel(logging.INFO)
