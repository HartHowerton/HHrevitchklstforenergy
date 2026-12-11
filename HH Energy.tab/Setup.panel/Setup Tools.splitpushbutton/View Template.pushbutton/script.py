"""Creates or resets the HH_ENERGY_3D view template for the HH Energy 3D view. It controls only V/G Model and Annotation and the HH view parameters."""
from pyrevit import revit
import hh_energy
import hh_energy_message as msg

doc = revit.doc
try:
    with revit.Transaction("HH Energy: View Template"):
        template = hh_energy.ensure_view_template(doc)
except Exception as error:
    msg.error("The view template couldn't be set up", "Nothing was changed.", details=error,
              exit=True)

missing = hh_energy.missing_view_parameters(template)
if missing:
    msg.info("The view template is ready",
             "'{}' is ready. One thing wasn't set: this model has no view parameter named "
             "{}.".format(hh_energy.TEMPLATE_NAME, ", ".join(missing)))
else:
    msg.success("The view template is ready", "'{}' is ready.".format(hh_energy.TEMPLATE_NAME))
