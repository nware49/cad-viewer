"""swcad: read the display tessellation stored in SolidWorks files and write glTF.

No SolidWorks install, licence or network access is needed: SolidWorks saves
the triangles it draws on screen inside every part and assembly, and this
package decodes those. Standard library only.
"""

from .document import Document, SolidWorksFormatError, leaves, load  # noqa: F401
from .gltf import to_glb  # noqa: F401
