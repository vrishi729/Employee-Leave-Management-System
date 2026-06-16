from flask import Flask, render_template, redirect, url_for, request, flash
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from functools import wraps
from datetime import datetime, date, timedelta
from config import Config
from models import db, User, LeaveType, LeaveBalance, LeaveRequest, LeavePolicy, AuditLog

# ─── App Setup ────────────────────────────────────────────────────────────────

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'warning'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ─── Decorators ───────────────────────────────────────────────────────────────

def role_required(*roles):
    """Restrict access to specific roles."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if current_user.role not in roles:
                flash('You do not have permission to access this page.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def log_action(user_id, action, details=None):
    """Log an action to the audit log."""
    entry = AuditLog(user_id=user_id, action=action, details=details)
    db.session.add(entry)
    db.session.commit()


# ─── Context Processor ────────────────────────────────────────────────────────

@app.context_processor
def inject_now():
    return {'now': datetime.utcnow()}


# ─── Auth Routes ──────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password) and user.is_active:
            login_user(user)
            log_action(user.id, 'Login', f'{user.full_name} logged in')
            flash(f'Welcome back, {user.first_name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('Invalid username or password.', 'danger')

    return render_template('auth/login.html')


@app.route('/logout')
@login_required
def logout():
    log_action(current_user.id, 'Logout', f'{current_user.full_name} logged out')
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# ─── Dashboard ────────────────────────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    role = current_user.role
    current_year = date.today().year

    if role == 'admin':
        total_employees = User.query.filter_by(role='employee', is_active=True).count()
        total_managers = User.query.filter_by(role='manager', is_active=True).count()
        pending_requests = LeaveRequest.query.filter_by(status='pending').count()
        approved_today = LeaveRequest.query.filter(
            LeaveRequest.status == 'approved',
            LeaveRequest.start_date <= date.today(),
            LeaveRequest.end_date >= date.today()
        ).count()
        recent_requests = LeaveRequest.query.order_by(LeaveRequest.created_at.desc()).limit(10).all()
        return render_template('dashboard.html',
                               total_employees=total_employees,
                               total_managers=total_managers,
                               pending_requests=pending_requests,
                               approved_today=approved_today,
                               recent_requests=recent_requests)

    elif role == 'manager':
        team_ids = [m.id for m in current_user.team_members]
        pending_requests = LeaveRequest.query.filter(
            LeaveRequest.user_id.in_(team_ids),
            LeaveRequest.status == 'pending'
        ).order_by(LeaveRequest.created_at.desc()).all()
        team_on_leave = LeaveRequest.query.filter(
            LeaveRequest.user_id.in_(team_ids),
            LeaveRequest.status == 'approved',
            LeaveRequest.start_date <= date.today(),
            LeaveRequest.end_date >= date.today()
        ).all()
        return render_template('dashboard.html',
                               pending_requests=pending_requests,
                               team_on_leave=team_on_leave,
                               team_count=len(team_ids))

    else:  # employee
        balances = LeaveBalance.query.filter_by(user_id=current_user.id, year=current_year).all()
        recent = LeaveRequest.query.filter_by(user_id=current_user.id)\
            .order_by(LeaveRequest.created_at.desc()).limit(5).all()
        return render_template('dashboard.html', balances=balances, recent_requests=recent)


# ─── Employee: Apply for Leave ────────────────────────────────────────────────

@app.route('/leave/apply', methods=['GET', 'POST'])
@login_required
@role_required('employee')
def apply_leave():
    leave_types = LeaveType.query.filter_by(is_active=True).all()
    current_year = date.today().year

    if request.method == 'POST':
        leave_type_id = int(request.form.get('leave_type_id'))
        start_date = datetime.strptime(request.form.get('start_date'), '%Y-%m-%d').date()
        end_date = datetime.strptime(request.form.get('end_date'), '%Y-%m-%d').date()
        reason = request.form.get('reason', '').strip()

        # Validation
        if end_date < start_date:
            flash('End date cannot be before start date.', 'danger')
            return render_template('leave/apply.html', leave_types=leave_types)

        total_days = (end_date - start_date).days + 1

        # Check weekends (exclude Sat/Sun)
        business_days = 0
        current = start_date
        while current <= end_date:
            if current.weekday() < 5:
                business_days += 1
            current += timedelta(days=1)
        total_days = business_days

        if total_days <= 0:
            flash('Selected dates fall entirely on weekends.', 'danger')
            return render_template('leave/apply.html', leave_types=leave_types)

        # Check balance
        balance = LeaveBalance.query.filter_by(
            user_id=current_user.id, leave_type_id=leave_type_id, year=current_year
        ).first()

        if not balance or balance.remaining_days < total_days:
            flash(f'Insufficient leave balance. You have {balance.remaining_days if balance else 0} days remaining.', 'danger')
            return render_template('leave/apply.html', leave_types=leave_types)

        # Check overlapping requests
        overlap = LeaveRequest.query.filter(
            LeaveRequest.user_id == current_user.id,
            LeaveRequest.status.in_(['pending', 'approved']),
            LeaveRequest.start_date <= end_date,
            LeaveRequest.end_date >= start_date
        ).first()

        if overlap:
            flash('You already have a leave request overlapping with these dates.', 'danger')
            return render_template('leave/apply.html', leave_types=leave_types)

        # Check policy constraints
        policy = LeavePolicy.query.filter_by(is_active=True).first()
        if policy:
            if total_days > policy.max_consecutive_days:
                flash(f'Exceeds maximum consecutive days ({policy.max_consecutive_days}).', 'danger')
                return render_template('leave/apply.html', leave_types=leave_types)
            days_notice = (start_date - date.today()).days
            if days_notice < policy.min_days_notice:
                flash(f'Minimum {policy.min_days_notice} day(s) notice required.', 'danger')
                return render_template('leave/apply.html', leave_types=leave_types)

        # Create request
        leave_request = LeaveRequest(
            user_id=current_user.id,
            leave_type_id=leave_type_id,
            start_date=start_date,
            end_date=end_date,
            total_days=total_days,
            reason=reason,
            status='pending'
        )
        db.session.add(leave_request)
        db.session.commit()

        log_action(current_user.id, 'Leave Applied',
                   f'Applied for {total_days} days from {start_date} to {end_date}')
        flash('Leave request submitted successfully! Waiting for manager approval.', 'success')
        return redirect(url_for('leave_history'))

    return render_template('leave/apply.html', leave_types=leave_types)


# ─── Employee: Leave History ──────────────────────────────────────────────────

@app.route('/leave/history')
@login_required
@role_required('employee')
def leave_history():
    requests = LeaveRequest.query.filter_by(user_id=current_user.id)\
        .order_by(LeaveRequest.created_at.desc()).all()
    current_year = date.today().year
    balances = LeaveBalance.query.filter_by(user_id=current_user.id, year=current_year).all()
    return render_template('leave/history.html', requests=requests, balances=balances)


# ─── Manager: View Leave Requests ────────────────────────────────────────────

@app.route('/leave/requests')
@login_required
@role_required('manager')
def leave_requests():
    team_ids = [m.id for m in current_user.team_members]
    status_filter = request.args.get('status', 'pending')

    query = LeaveRequest.query.filter(LeaveRequest.user_id.in_(team_ids))
    if status_filter != 'all':
        query = query.filter_by(status=status_filter)

    requests = query.order_by(LeaveRequest.created_at.desc()).all()
    return render_template('leave/requests.html', requests=requests, status_filter=status_filter)


# ─── Manager: Approve Leave ──────────────────────────────────────────────────

@app.route('/leave/approve/<int:request_id>', methods=['POST'])
@login_required
@role_required('manager')
def approve_leave(request_id):
    leave_req = LeaveRequest.query.get_or_404(request_id)
    comment = request.form.get('comment', '').strip()

    # Verify this request belongs to manager's team
    team_ids = [m.id for m in current_user.team_members]
    if leave_req.user_id not in team_ids:
        flash('You can only approve requests from your team.', 'danger')
        return redirect(url_for('leave_requests'))

    if leave_req.status != 'pending':
        flash('This request has already been processed.', 'warning')
        return redirect(url_for('leave_requests'))

    # Approve and deduct balance
    leave_req.status = 'approved'
    leave_req.reviewed_by = current_user.id
    leave_req.review_comment = comment
    leave_req.updated_at = datetime.utcnow()

    current_year = leave_req.start_date.year
    balance = LeaveBalance.query.filter_by(
        user_id=leave_req.user_id,
        leave_type_id=leave_req.leave_type_id,
        year=current_year
    ).first()

    if balance:
        balance.used_days += leave_req.total_days

    db.session.commit()

    log_action(current_user.id, 'Leave Approved',
               f'Approved leave request #{leave_req.id} for {leave_req.applicant.full_name}')
    flash(f'Leave request approved for {leave_req.applicant.full_name}.', 'success')
    return redirect(url_for('leave_requests'))


# ─── Manager: Reject Leave ───────────────────────────────────────────────────

@app.route('/leave/reject/<int:request_id>', methods=['POST'])
@login_required
@role_required('manager')
def reject_leave(request_id):
    leave_req = LeaveRequest.query.get_or_404(request_id)
    comment = request.form.get('comment', '').strip()

    team_ids = [m.id for m in current_user.team_members]
    if leave_req.user_id not in team_ids:
        flash('You can only reject requests from your team.', 'danger')
        return redirect(url_for('leave_requests'))

    if leave_req.status != 'pending':
        flash('This request has already been processed.', 'warning')
        return redirect(url_for('leave_requests'))

    leave_req.status = 'rejected'
    leave_req.reviewed_by = current_user.id
    leave_req.review_comment = comment
    leave_req.updated_at = datetime.utcnow()
    db.session.commit()

    log_action(current_user.id, 'Leave Rejected',
               f'Rejected leave request #{leave_req.id} for {leave_req.applicant.full_name}')
    flash(f'Leave request rejected for {leave_req.applicant.full_name}.', 'warning')
    return redirect(url_for('leave_requests'))


# ─── Admin: Manage Employees ─────────────────────────────────────────────────

@app.route('/admin/employees')
@login_required
@role_required('admin')
def admin_employees():
    employees = User.query.filter_by(role='employee').order_by(User.first_name).all()
    return render_template('admin/employees.html', employees=employees)


@app.route('/admin/managers')
@login_required
@role_required('admin')
def admin_managers():
    managers = User.query.filter_by(role='manager').order_by(User.first_name).all()
    return render_template('admin/managers.html', managers=managers)


@app.route('/admin/add-user', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_add_user():
    managers = User.query.filter_by(role='manager', is_active=True).all()

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        role = request.form.get('role', 'employee')
        department = request.form.get('department', '').strip()
        manager_id = request.form.get('manager_id')

        # Validation
        if User.query.filter_by(username=username).first():
            flash('Username already exists.', 'danger')
            return render_template('admin/add_user.html', managers=managers)
        if User.query.filter_by(email=email).first():
            flash('Email already exists.', 'danger')
            return render_template('admin/add_user.html', managers=managers)

        user = User(
            username=username, email=email,
            first_name=first_name, last_name=last_name,
            role=role, department=department,
            manager_id=int(manager_id) if manager_id else None
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        # Create leave balances for the new user
        current_year = date.today().year
        leave_types = LeaveType.query.filter_by(is_active=True).all()
        for lt in leave_types:
            balance = LeaveBalance(
                user_id=user.id, leave_type_id=lt.id,
                year=current_year, total_days=lt.days_per_year, used_days=0
            )
            db.session.add(balance)
        db.session.commit()

        log_action(current_user.id, 'User Created',
                   f'Created {role} account for {first_name} {last_name}')
        flash(f'{role.capitalize()} "{first_name} {last_name}" added successfully!', 'success')
        return redirect(url_for('admin_employees') if role == 'employee' else url_for('admin_managers'))

    return render_template('admin/add_user.html', managers=managers)


@app.route('/admin/delete-user/<int:user_id>', methods=['POST'])
@login_required
@role_required('admin')
def admin_delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot delete yourself.', 'danger')
        return redirect(url_for('admin_employees'))

    name = user.full_name
    role = user.role

    # Delete related records
    LeaveBalance.query.filter_by(user_id=user.id).delete()
    LeaveRequest.query.filter_by(user_id=user.id).delete()
    AuditLog.query.filter_by(user_id=user.id).delete()

    # Unassign team members if deleting a manager
    if user.role == 'manager':
        for member in user.team_members:
            member.manager_id = None

    db.session.delete(user)
    db.session.commit()

    log_action(current_user.id, 'User Deleted', f'Deleted {role} "{name}"')
    flash(f'{role.capitalize()} "{name}" has been deleted.', 'success')
    return redirect(url_for('admin_employees') if role == 'employee' else url_for('admin_managers'))


@app.route('/admin/toggle-user/<int:user_id>', methods=['POST'])
@login_required
@role_required('admin')
def admin_toggle_user(user_id):
    user = User.query.get_or_404(user_id)
    user.is_active = not user.is_active
    db.session.commit()
    status = 'activated' if user.is_active else 'deactivated'
    log_action(current_user.id, f'User {status.capitalize()}', f'{status.capitalize()} {user.full_name}')
    flash(f'{user.full_name} has been {status}.', 'success')
    return redirect(request.referrer or url_for('admin_employees'))


# ─── Admin: Leave Types ──────────────────────────────────────────────────────

@app.route('/admin/leave-types', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_leave_types():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        days_per_year = int(request.form.get('days_per_year', 0))
        description = request.form.get('description', '').strip()

        if LeaveType.query.filter_by(name=name).first():
            flash('Leave type already exists.', 'danger')
        else:
            lt = LeaveType(name=name, days_per_year=days_per_year, description=description)
            db.session.add(lt)
            db.session.commit()

            # Create balances for all employees/managers
            current_year = date.today().year
            users = User.query.filter(User.role.in_(['employee', 'manager'])).all()
            for u in users:
                bal = LeaveBalance(user_id=u.id, leave_type_id=lt.id,
                                   year=current_year, total_days=days_per_year, used_days=0)
                db.session.add(bal)
            db.session.commit()

            log_action(current_user.id, 'Leave Type Created', f'Created leave type "{name}"')
            flash(f'Leave type "{name}" created successfully!', 'success')

    leave_types = LeaveType.query.order_by(LeaveType.name).all()
    return render_template('admin/leave_types.html', leave_types=leave_types)


@app.route('/admin/delete-leave-type/<int:lt_id>', methods=['POST'])
@login_required
@role_required('admin')
def admin_delete_leave_type(lt_id):
    lt = LeaveType.query.get_or_404(lt_id)
    name = lt.name
    LeaveBalance.query.filter_by(leave_type_id=lt.id).delete()
    LeaveRequest.query.filter_by(leave_type_id=lt.id).delete()
    db.session.delete(lt)
    db.session.commit()
    log_action(current_user.id, 'Leave Type Deleted', f'Deleted leave type "{name}"')
    flash(f'Leave type "{name}" deleted.', 'success')
    return redirect(url_for('admin_leave_types'))


# ─── Admin: Leave Policies ───────────────────────────────────────────────────

@app.route('/admin/leave-policies', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_leave_policies():
    if request.method == 'POST':
        policy_id = request.form.get('policy_id')
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        max_consecutive = int(request.form.get('max_consecutive_days', 30))
        min_notice = int(request.form.get('min_days_notice', 1))
        carry_forward = request.form.get('carry_forward_allowed') == 'on'
        carry_max = int(request.form.get('carry_forward_max_days', 0))

        if policy_id:
            policy = LeavePolicy.query.get(int(policy_id))
            if policy:
                policy.name = name
                policy.description = description
                policy.max_consecutive_days = max_consecutive
                policy.min_days_notice = min_notice
                policy.carry_forward_allowed = carry_forward
                policy.carry_forward_max_days = carry_max
                policy.updated_at = datetime.utcnow()
                flash(f'Policy "{name}" updated.', 'success')
        else:
            policy = LeavePolicy(
                name=name, description=description,
                max_consecutive_days=max_consecutive, min_days_notice=min_notice,
                carry_forward_allowed=carry_forward, carry_forward_max_days=carry_max
            )
            db.session.add(policy)
            flash(f'Policy "{name}" created.', 'success')

        db.session.commit()
        log_action(current_user.id, 'Leave Policy Updated', f'Updated/created policy "{name}"')

    policies = LeavePolicy.query.order_by(LeavePolicy.name).all()
    return render_template('admin/leave_policies.html', policies=policies)


@app.route('/admin/delete-policy/<int:policy_id>', methods=['POST'])
@login_required
@role_required('admin')
def admin_delete_policy(policy_id):
    policy = LeavePolicy.query.get_or_404(policy_id)
    name = policy.name
    db.session.delete(policy)
    db.session.commit()
    log_action(current_user.id, 'Leave Policy Deleted', f'Deleted policy "{name}"')
    flash(f'Policy "{name}" deleted.', 'success')
    return redirect(url_for('admin_leave_policies'))


# ─── Admin: View All Details ─────────────────────────────────────────────────

@app.route('/admin/details')
@login_required
@role_required('admin')
def admin_details():
    employees = User.query.filter_by(role='employee').order_by(User.first_name).all()
    managers = User.query.filter_by(role='manager').order_by(User.first_name).all()
    current_year = date.today().year
    return render_template('admin/details.html',
                           employees=employees, managers=managers, current_year=current_year)


# ─── Admin: Reports ──────────────────────────────────────────────────────────

@app.route('/admin/reports')
@login_required
@role_required('admin')
def admin_reports():
    current_year = date.today().year

    # Summary stats
    total_requests = LeaveRequest.query.filter(
        db.extract('year', LeaveRequest.created_at) == current_year
    ).count()
    approved_count = LeaveRequest.query.filter(
        db.extract('year', LeaveRequest.created_at) == current_year,
        LeaveRequest.status == 'approved'
    ).count()
    rejected_count = LeaveRequest.query.filter(
        db.extract('year', LeaveRequest.created_at) == current_year,
        LeaveRequest.status == 'rejected'
    ).count()
    pending_count = LeaveRequest.query.filter_by(status='pending').count()

    # Leave type breakdown
    leave_types = LeaveType.query.filter_by(is_active=True).all()
    type_stats = []
    for lt in leave_types:
        count = LeaveRequest.query.filter(
            LeaveRequest.leave_type_id == lt.id,
            db.extract('year', LeaveRequest.created_at) == current_year
        ).count()
        type_stats.append({'name': lt.name, 'count': count})

    # Department breakdown
    departments = db.session.query(User.department).filter(User.department.isnot(None)).distinct().all()
    dept_stats = []
    for (dept,) in departments:
        if dept:
            users_in_dept = User.query.filter_by(department=dept).all()
            user_ids = [u.id for u in users_in_dept]
            dept_count = LeaveRequest.query.filter(
                LeaveRequest.user_id.in_(user_ids),
                db.extract('year', LeaveRequest.created_at) == current_year
            ).count()
            dept_stats.append({'name': dept, 'count': dept_count})

    # Recent audit logs
    audit_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(20).all()

    return render_template('admin/reports.html',
                           total_requests=total_requests,
                           approved_count=approved_count,
                           rejected_count=rejected_count,
                           pending_count=pending_count,
                           type_stats=type_stats,
                           dept_stats=dept_stats,
                           audit_logs=audit_logs,
                           current_year=current_year)


# ─── Admin: Status of Leave  ─────────────────────────────────────────────────

@app.route('/admin/leave-status')
@login_required
@role_required('admin')
def admin_leave_status():
    status_filter = request.args.get('status', 'all')
    query = LeaveRequest.query
    if status_filter != 'all':
        query = query.filter_by(status=status_filter)
    requests = query.order_by(LeaveRequest.created_at.desc()).all()
    return render_template('admin/leave_status.html', requests=requests, status_filter=status_filter)


# ─── Profile ─────────────────────────────────────────────────────────────────

@app.route('/profile')
@login_required
def profile():
    current_year = date.today().year
    balances = LeaveBalance.query.filter_by(user_id=current_user.id, year=current_year).all()
    return render_template('profile.html', balances=balances)


# ─── Initialize Database ─────────────────────────────────────────────────────

with app.app_context():
    db.create_all()


# ─── Run ──────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    app.run(debug=True, port=5000)
