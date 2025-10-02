from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
import psycopg
from werkzeug.security import generate_password_hash, check_password_hash
import time
from config import Config

def get_db_connection():
    try:
        return psycopg.connect(
            host=Config.DB_HOST,
            port=Config.DB_PORT,
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            dbname=Config.DB_NAME
        )
    except Exception as error:
        print("Erreur lors de la connexion à la base de données :", error)
        return None

app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = Config.SECRET_KEY
@app.route('/login', methods=['GET', 'POST'])
@app.route('/', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username_or_email = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        if conn is None:
            flash("Erreur de connexion à la base de données.", "error")
            return render_template('login.html')
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, username, password_hash FROM users WHERE username = %s OR email = %s",
                            (username_or_email, username_or_email))
                user = cur.fetchone()
                if user and check_password_hash(user[2], password):
                    session['user_id'] = user[0]
                    session['username'] = user[1]
                    flash("Connexion réussie !", "success")
                    return redirect(url_for('dashboard'))
                else:
                    flash("Pseudo/Email ou mot de passe incorrect.", "error")
        except Exception as error:
            flash("Erreur lors de la connexion : " + str(error), "error")
        finally:
            conn.close()
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        password_hash = generate_password_hash(password, method='pbkdf2:sha256')
        conn = get_db_connection()
        if conn is None:
            flash("Erreur de connexion à la base de données.", "error")
            return render_template('register.html')
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s) RETURNING id, username",
                            (username, email, password_hash))
                user = cur.fetchone()
                if user:
                    conn.commit()
                    session['user_id'] = user[0]
                    session['username'] = user[1]
                    flash("Inscription réussie ! Bienvenue, " + username + " !", "success")
                    return redirect(url_for('dashboard'))
                else:
                    flash("Erreur lors de la création du compte.", "error")
        except psycopg.Error as e:
            flash("Erreur lors de l'inscription (pseudo ou email déjà pris ?) : " + str(e), "error")
        except Exception as e:
            flash("Erreur inattendue : " + str(e), "error")
        finally:
            conn.close()
    return render_template('register.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        flash("Veuillez vous connecter.", "error")
        return redirect(url_for('login'))
    conn = get_db_connection()
    if conn is None:
        flash("Erreur de connexion à la base de données.", "error")
        return redirect(url_for('login'))
    try:
        with conn.cursor() as cur:

            cur.execute('SELECT lid, name FROM levels WHERE lid >= 1 ORDER BY lid')
            levels = cur.fetchall()
    except Exception as error:
        flash("Erreur lors du chargement des niveaux : " + str(error), "error")
        return redirect(url_for('login'))
    finally:
        conn.close()
    return render_template('dashboard.html', username=session['username'], levels=levels)

@app.route('/play/<int:level_id>')
def play(level_id):
    if 'user_id' not in session:
        flash("Veuillez vous connecter.", "error")
        return redirect(url_for('login'))


    conn = get_db_connection()
    if conn is None:
        flash("Erreur de connexion à la base de données.", "error")
        return redirect(url_for('dashboard'))

    try:
        with conn.cursor() as cur:
            cur.execute('SELECT name, lvl, hinth, hintv FROM levels WHERE lid = %s', (level_id,))
            level = cur.fetchone()
            if not level:
                flash("Niveau non trouvé.", "error")
                return redirect(url_for('dashboard'))

            level_name, lvl, hinth, hintv = level
            start_time = time.time()
            return render_template('play.html', level_id=level_id, level_name=level_name, lvl=lvl,
                                 row_hints=hintv, col_hints=hinth, start_time=start_time)

    except Exception as error:
        flash("Erreur lors du chargement du niveau : " + str(error), "error")
        return redirect(url_for('dashboard'))

    finally:
        conn.close()

@app.route('/submit/<int:level_id>', methods=['POST'])
def submit(level_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Veuillez vous connecter.'})

    data = request.get_json()
    submitted_grid = data.get('grid')
    time_taken = data.get('time_taken')

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Erreur de connexion à la base de données.'})

    try:
        with conn.cursor() as cur:
            cur.execute('SELECT lvl FROM levels WHERE lid = %s', (level_id,))
            level = cur.fetchone()
            if not level:
                return jsonify({'success': False, 'message': 'Niveau non trouvé.'})

            correct_grid = [list(map(int, level[0][i:i+8])) for i in range(0, 64, 8)]

            is_correct = True
            for i in range(8):
                for j in range(8):
                    if correct_grid[i][j] in [2, 3]:
                        continue
                    if (correct_grid[i][j] == 1 and submitted_grid[i][j] != 1) or \
                       (correct_grid[i][j] == 0 and submitted_grid[i][j] == 1):
                        is_correct = False
                        break
                if not is_correct:
                    break

            if is_correct:
                cur.execute(
                    'INSERT INTO scores (user_id, level_id, time_taken) VALUES (%s, %s, %s)',
                    (session['user_id'], level_id, time_taken)
                )
                conn.commit()
                return jsonify({'success': True, 'redirect': url_for('results', level=level_id)})
            else:
                return jsonify({'success': False, 'message': 'La grille est incorrecte. Vérifiez vos murs !'})

    except Exception as error:
        return jsonify({'success': False, 'message': f'Erreur lors de la soumission : {str(error)}'})
    finally:
        conn.close()

@app.route('/results')
def results():
    if 'user_id' not in session:
        flash("Veuillez vous connecter.", "error")
        return redirect(url_for('login'))

    level_id = request.args.get('level', type=int)
    if not level_id:
        flash("Aucun niveau spécifié.", "error")
        return redirect(url_for('dashboard'))

    conn = get_db_connection()
    if conn is None:
        flash("Erreur de connexion à la base de données.", "error")
        return redirect(url_for('dashboard'))

    try:
        with conn.cursor() as cur:
            cur.execute('SELECT name FROM levels WHERE lid = %s', (level_id,))
            level_name = cur.fetchone()
            if not level_name:
                flash("Niveau non trouvé.", "error")
                return redirect(url_for('dashboard'))
            level_name = level_name[0]

            cur.execute(
                'SELECT time_taken FROM scores WHERE user_id = %s AND level_id = %s ORDER BY created_at DESC LIMIT 1',
                (session['user_id'], level_id)
            )
            user_time = cur.fetchone()[0] if cur.rowcount > 0 else "N/A"

            cur.execute(
                'SELECT u.username, MIN(s.time_taken) as best_time FROM scores s JOIN users u ON s.user_id = u.id WHERE s.level_id = %s GROUP BY u.id, u.username ORDER BY best_time ASC LIMIT 10',
                (level_id,)
            )
            level_scores = cur.fetchall()

            cur.execute(
                'SELECT u.username, COUNT(DISTINCT s.level_id), AVG(s.time_taken) FROM scores s JOIN users u ON s.user_id = u.id GROUP BY u.id, u.username ORDER BY 2 DESC, 3 ASC LIMIT 10'
            )
            global_scores = cur.fetchall()

    except Exception as error:
        flash(f"Erreur lors du chargement des résultats : {str(error)}", "error")
        return redirect(url_for('dashboard'))
    finally:
        conn.close()

    return render_template(
        'results.html',
        level_name=level_name,
        user_time=user_time if user_time != "N/A" else "Niveau non complété",
        level_scores=level_scores,
        global_scores=[(row[0], row[1], round(row[2], 2)) for row in global_scores]
    )
@app.route('/rules')
def rules():
    if 'user_id' not in session:
        flash("Veuillez vous connecter.", "error")
        return redirect(url_for('login'))
    else:
        return render_template('rules.html')

@app.route('/tempResult')
def tempResult():
    if 'user_id' not in session:
        flash("Veuillez vous connecter.", "error")
        return redirect(url_for('login'))
    conn = get_db_connection()
    if conn is None:
        flash("Erreur de connexion à la base de données.", "error")
        return redirect(url_for('login'))
    try:
        with conn.cursor() as cur:
            # Récupérer les niveaux terminés par l'utilisateur
            cur.execute(
                'SELECT DISTINCT l.lid, l.name FROM scores s JOIN levels l ON s.level_id = l.lid WHERE s.user_id = %s ORDER BY l.lid',
                (session['user_id'],)
            )
            levels = cur.fetchall()
            if not levels:
                flash("Aucun niveau terminé.", "info")
    except Exception as error:
        flash("Erreur lors du chargement des niveaux : " + str(error), "error")
        return redirect(url_for('login'))
    finally:
        conn.close()
    return render_template('tempResult.html', username=session['username'], levels=levels)


@app.route('/logout')
def logout():
    session.pop('user_id', None)
    session.pop('username', None)
    flash("Vous êtes déconnecté.", "success")
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True)