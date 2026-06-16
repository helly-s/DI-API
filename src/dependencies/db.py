from typing import Annotated

from fastapi import Depends
from pymongo.database import Database

from src.config.settings import Settings, get_settings
from src.db.session import MongoDBClient


def get_db(settings: Annotated[Settings, Depends(get_settings)]) -> Database:
    return MongoDBClient.get_instance().get_database(settings.MONGODB_DB_NAME)


DatabaseDep = Annotated[Database, Depends(get_db)]