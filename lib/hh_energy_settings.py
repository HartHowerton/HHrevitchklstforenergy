"""HH Energy settings stored in the Revit model itself.

They live in extensible storage on Project Information, so they travel with
the model (cloud models included) and every user and the Grasshopper scripts
see the same values. The Grasshopper scripts read SaveFolder through their
doc input; keep SCHEMA_GUID and the field names in step with the
stored_folder() copies there. Fields can never change once a model has the
schema: add a new schema instead.
"""
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit import DB
from Autodesk.Revit.DB.ExtensibleStorage import AccessLevel, Entity, Schema, SchemaBuilder
from System import Guid, String

SCHEMA_GUID = "7be241c8-c630-4c0e-8e9a-1c8f71215fd4"
SCHEMA_NAME = "HHEnergySettings"
SAVE_FOLDER = "SaveFolder"
# Selected zone levels, one name per line (a plain string keeps the schema simple).
ZONE_LEVELS = "ZoneLevels"


def _schema(create=False):
    schema = Schema.Lookup(Guid(SCHEMA_GUID))
    if schema is None and create:
        builder = SchemaBuilder(Guid(SCHEMA_GUID))
        builder.SetSchemaName(SCHEMA_NAME)
        builder.SetReadAccessLevel(AccessLevel.Public)
        builder.SetWriteAccessLevel(AccessLevel.Public)
        builder.SetDocumentation("HH Energy pyRevit extension settings")
        builder.AddSimpleField(SAVE_FOLDER, clr.GetClrType(String))
        builder.AddSimpleField(ZONE_LEVELS, clr.GetClrType(String))
        schema = builder.Finish()
    return schema


def _read(doc, field):
    schema = _schema()
    if schema is None:
        return None
    entity = doc.ProjectInformation.GetEntity(schema)
    if entity is None or not entity.IsValid():
        return None
    return entity.Get[String](field) or None


def save_folder(doc):
    """The save folder chosen in the plugin, or None."""
    return _read(doc, SAVE_FOLDER)


def zone_levels(doc):
    """Names of the levels chosen for zones, or None if never chosen."""
    text = _read(doc, ZONE_LEVELS)
    return [name for name in text.split("\n") if name] if text else None


def store(doc, folder, level_names):
    """Save both settings. Needs an open transaction; in a workshared model
    Project Information must not be checked out by someone else."""
    schema = _schema(create=True)
    entity = doc.ProjectInformation.GetEntity(schema)
    if entity is None or not entity.IsValid():
        entity = Entity(schema)
    entity.Set[String](SAVE_FOLDER, folder or "")
    entity.Set[String](ZONE_LEVELS, "\n".join(level_names))
    doc.ProjectInformation.SetEntity(entity)
