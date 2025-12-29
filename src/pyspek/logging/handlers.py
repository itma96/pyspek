from logging.handlers import SocketHandler
from pyspek.logging.formatter import LogstashFormatter


class TCPLogstashHandler(SocketHandler):
    """
    A handler class which sends logging records, in json format,
    to Logstash.
    """

    def __init__(self, host, port, tag=None):
        super().__init__(host, port)

    def makePickle(self, record):
        return self.formatter.format(record) + b'\n'
