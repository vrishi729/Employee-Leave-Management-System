# Leave Management System - Startup Guide

## ✅ Setup Complete!

Your application is now ready to run locally on your system.

### 🚀 How to START the Application

**Option 1: Quick Start (Recommended)**
```powershell
cd "c:\Users\mdadi\OneDrive\Desktop\ELMS"
python app.py
```

**Option 2: Using Flask CLI**
```powershell
cd "c:\Users\mdadi\OneDrive\Desktop\ELMS"
$env:FLASK_APP="app.py"
python -m flask run --debug
```

### 🌐 Access the Application

Once the server is running, open your browser and navigate to:
```
http://localhost:5000
```

### 👤 Login Credentials

The database has been seeded with sample users:

| Role | Username | Password |
|------|----------|----------|
| Admin | admin | admin123 |
| Manager | john.manager | manager123 |
| Manager | sarah.manager | manager123 |
| Employee | alice.emp | employee123 |
| Employee | bob.emp | employee123 |
| Employee | carol.emp | employee123 |
| Employee | dave.emp | employee123 |

### 📁 Project Structure

```
ELMS/
├── app.py              # Main Flask application
├── config.py           # Configuration settings
├── models.py           # Database models
├── seed.py            # Database initialization script
├── requirements.txt    # Python dependencies
├── static/
│   ├── css/           # Stylesheets
│   └── js/            # JavaScript files
├── templates/         # HTML templates
│   ├── base.html
│   ├── dashboard.html
│   ├── profile.html
│   ├── admin/        # Admin pages
│   ├── auth/         # Authentication pages
│   └── leave/        # Leave management pages
├── instance/         # Instance-specific files (database)
└── venv/            # Virtual environment
```

### 🔧 To STOP the Application

Press `Ctrl+C` in the terminal where the server is running.

### 🔄 To Restart Database (Reset Sample Data)

If you need to reset the database to its initial state:
```powershell
cd "c:\Users\mdadi\OneDrive\Desktop\ELMS"
rm -Force elms.db   # Delete the database file
python seed.py      # Run the seeding script again
```

### 📋 Features Available

- **User Authentication** - Login/Logout functionality
- **Leave Management** - Apply for leave, view leave history
- **Admin Panel** - Manage users, leave types, policies, and approvals
- **Employee Dashboard** - View leave balance and submit requests
- **Manager Portal** - Approve/Reject leave requests
- **Audit Log** - Track user actions in the system

### ⚙️ Dependencies Installed

- Flask 3.0.0
- Flask-SQLAlchemy 3.1.1
- Flask-Login 0.6.3
- Werkzeug 3.0.1
- SQLAlchemy 2.0.46

### 📊 Database

- **Type**: SQLite
- **Location**: `./instance/elms.db` (created automatically)
- **Auto-initialization**: Database tables are created on first app start

### 💡 Development Tips

1. **Debug Mode**: The app runs with `debug=True` by default, enabling auto-reload on code changes
2. **Database Changes**: If you modify models.py, the database will auto-update on restart
3. **Static Files**: CSS and JS changes will be reflected immediately in the browser (refresh required)
4. **Template Changes**: HTML template changes are reflected immediately (refresh required)

---

**Happy coding!** 🎉
