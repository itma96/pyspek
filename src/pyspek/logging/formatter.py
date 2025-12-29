import traceback
import logging
import socket
import sys
import json
from datetime import datetime


class LogstashFormatterBase(logging.Formatter):

    def __init__(self, fmt=None, datefmt=None, tag=None):
        super().__init__(fmt=fmt, datefmt=datefmt)
        self.tag = tag if tag is not None else ''
        self.host = socket.getfqdn()

    def get_extra_fields(self, record):
        # The list contains all the attributes listed in
        # http://docs.python.org/library/logging.html#logrecord-attributes
        skip_list = (
            'args', 'asctime', 'created', 'exc_info', 'exc_text', 'filename',
            'funcName', 'id', 'levelname', 'levelno', 'lineno', 'module',
            'msecs', 'msecs', 'message', 'msg', 'name', 'pathname', 'process',
            'processName', 'relativeCreated', 'thread', 'threadName', 'extra',
            'auth_token', 'password', 'stack_info')

        easy_types = (str, bool, dict, float, int, list, type(None))

        fields = {}

        for key, value in record.__dict__.items():
            if key not in skip_list:
                if isinstance(value, easy_types):
                    fields[key] = value
                else:
                    fields[key] = repr(value)

        return fields

    def get_debug_fields(self, record):
        fields = {
            'stack_trace': self.format_exception(record.exc_info),
            'lineno': record.lineno,
            'process': record.process,
            'thread_name': record.threadName,
        }

        if not getattr(record, 'funcName', None):
            fields['funcName'] = record.funcName

        if not getattr(record, 'processName', None):
            fields['processName'] = record.processName

        return fields

    @classmethod
    def format_timestamp(cls, time):
        tstamp = datetime.utcfromtimestamp(time)
        return tstamp.strftime("%Y-%m-%dT%H:%M:%S") + "Z"

    @classmethod
    def format_exception(cls, exc_info):
        return ''.join(traceback.format_exception(*exc_info)) if exc_info else ''

    @classmethod
    def serialize(cls, message):
        return bytes(json.dumps(message, default=str), 'utf-8')


class LogstashFormatter(LogstashFormatterBase):
    """
    A formatter class which formats log records in JSON format
    suitable for Logstash.
    """

    def __init__(self, fmt=None, datefmt=None, tag=None):
        super().__init__(fmt=fmt, datefmt=datefmt, tag=tag)

    def format(self, record):
        message = {
            'tag': self.tag,
            'message': record.getMessage(),
            '@timestamp': self.format_timestamp(record.created),
            'level': record.levelname,
            '@extra_fields': self.get_extra_fields(record),
        }

        # If exception, add debug info
        if record.exc_info:
            message['@extra_fields'].update(self.get_debug_fields(record))

        return self.serialize(message)
