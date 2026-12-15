"""Dedicated reader for the ClarifySQL Render database."""
import os
import re

import certifi
import psycopg


def connect_render_reader() -> psycopg.Connection:
    host = os.environ["CLARIFYSQL_RENDER_DB_HOST"]
    password = os.environ["CLARIFYSQL_RENDER_READER_PASSWORD"]
    if not re.fullmatch(r"dpg-dcg48ljl550s73e8jq00-a\.[a-z0-9-]+-postgres\.render\.com", host) or not password:
        raise ValueError("Invalid hosted reader settings")
    return psycopg.connect(host=host, port=5432, dbname="clarifysql", user="clarifysql_app",
                           password=password, connect_timeout=5, sslmode="verify-full",
                           sslrootcert=certifi.where())
