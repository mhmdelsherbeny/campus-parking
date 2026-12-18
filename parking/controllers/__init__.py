from .access_controller import AccessController
from .admin_controller import AdminController
from .auth_controller import AuthController
from .enforcement_controller import EnforcementController
from .member_controller import MemberController
from .payment_controller import PaymentController
from .simulator_controller import SimulatorController
from .visitor_controller import VisitorController

# Open/Closed: a new screen area is a new controller class added to this list.
CONTROLLERS = [AuthController, MemberController, VisitorController, AccessController, EnforcementController,
               PaymentController, AdminController, SimulatorController]
