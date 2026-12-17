<?php
/**
 * Set up everything needed to launch ChemFlux-X from this Moodle, from the CLI.
 *
 * Creates an LTI 1.3 tool type, a course, a teacher, a student, and an External tool
 * activity pointing at the tool. Prints the client id and deployment id, which are what
 * `python -m app.register_platform` needs on the other side.
 *
 * Run inside the webserver container:
 *   php setup_lti.php --toolbase=http://localhost:5173
 */

define('CLI_SCRIPT', true);

require(__DIR__ . '/config.php');
require_once($CFG->libdir . '/clilib.php');
require_once($CFG->dirroot . '/mod/lti/locallib.php');
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->dirroot . '/user/lib.php');
require_once($CFG->dirroot . '/course/modlib.php');
require_once($CFG->libdir . '/enrollib.php');

list($options, $unrecognised) = cli_get_params(
    [
        'toolbase' => 'http://localhost:5173',
        'name' => 'ChemFlux-X',
        'password' => 'Password1!',
        'help' => false,
    ],
    ['h' => 'help']
);

if ($options['help']) {
    cli_writeln("php setup_lti.php --toolbase=http://localhost:5173");
    exit(0);
}

$base = rtrim($options['toolbase'], '/');
$admin = get_admin();
\core\session\manager::set_user($admin);

// ---------------------------------------------------------------- the tool type

$existing = $DB->get_record('lti_types', ['name' => $options['name']]);
if ($existing) {
    cli_writeln("Tool type already exists (id {$existing->id}); deleting and recreating.");
    lti_delete_type($existing->id);
}

$clientid = \mod_lti\local\ltiopenid\registration_helper::get()->new_clientid();

$type = new stdClass();
$type->name = $options['name'];
$type->baseurl = $base . '/';
$type->state = LTI_TOOL_STATE_CONFIGURED;
$type->ltiversion = LTI_VERSION_1P3;
$type->clientid = $clientid;
$type->description = 'Structure elucidation practice';

$config = new stdClass();
$config->lti_typename = $options['name'];
$config->lti_toolurl = $base . '/';
$config->lti_description = 'Structure elucidation practice';
$config->lti_ltiversion = LTI_VERSION_1P3;
$config->lti_clientid = $clientid;
$config->lti_keytype = LTI_JWK_KEYSET;
// The tool has no keyset yet: that arrives with AGS. Launch does not need one, because
// Moodle verifies nothing of ours during a launch - we verify Moodle.
$config->lti_publickeyset = $base . '/api/lti/jwks';
$config->lti_initiatelogin = $base . '/api/lti/login';
$config->lti_redirectionuris = $base . '/api/lti/launch';
$config->lti_coursevisible = LTI_COURSEVISIBLE_ACTIVITYCHOOSER;
$config->lti_sendname = LTI_SETTING_ALWAYS;
$config->lti_sendemailaddr = LTI_SETTING_ALWAYS;
$config->lti_acceptgrades = LTI_SETTING_NEVER;
$config->lti_launchcontainer = LTI_LAUNCH_CONTAINER_EMBED_NO_BLOCKS;

$typeid = lti_add_type($type, $config);
cli_writeln("Created tool type id {$typeid}");

// ---------------------------------------------------------------- course and people

$shortname = 'chemflux';
$course = $DB->get_record('course', ['shortname' => $shortname]);
if (!$course) {
    $course = create_course((object) [
        'fullname' => 'Organic Spectroscopy',
        'shortname' => $shortname,
        'category' => 1,
        'format' => 'topics',
        'numsections' => 1,
        'visible' => 1,
    ]);
    cli_writeln("Created course id {$course->id}");
} else {
    cli_writeln("Course already exists (id {$course->id})");
}

/**
 * Create a user if absent and enrol them in the course with the given role.
 *
 * @param string $username
 * @param string $firstname
 * @param string $lastname
 * @param string $email
 * @param string $rolename Role shortname, e.g. 'editingteacher' or 'student'.
 * @param stdClass $course The course to enrol them in.
 * @param string $password Plain-text password; this is a throwaway local site.
 * @return stdClass The user record.
 */
function ensure_user($username, $firstname, $lastname, $email, $rolename, $course, $password) {
    global $DB, $CFG;
    $user = $DB->get_record('user', ['username' => $username]);
    if (!$user) {
        $user = (object) [
            'username' => $username,
            'password' => $password,
            'firstname' => $firstname,
            'lastname' => $lastname,
            'email' => $email,
            'confirmed' => 1,
            'mnethostid' => $CFG->mnet_localhost_id,
            'auth' => 'manual',
        ];
        // user_create_user() is deprecated from Moodle 5.3 and emits a noisy notice with a
        // stack trace on every run; \core\user::create_user() does not exist before it.
        if (method_exists('\core\user', 'create_user')) {
            $user->id = \core\user::create_user($user, true, false);
        } else {
            $user->id = user_create_user($user, true, false);
        }
        cli_writeln("Created user {$username} (id {$user->id})");
    }
    $role = $DB->get_record('role', ['shortname' => $rolename]);
    $context = context_course::instance($course->id);
    if (!is_enrolled($context, $user->id)) {
        enrol_try_internal_enrol($course->id, $user->id, $role->id);
        cli_writeln("Enrolled {$username} as {$rolename}");
    }
    return $user;
}

ensure_user('teacher1', 'Tina', 'Teacher', 'teacher1@example.org', 'editingteacher',
    $course, $options['password']);
ensure_user('student1', 'Sam', 'Student', 'student1@example.org', 'student',
    $course, $options['password']);

// ---------------------------------------------------------------- the activity

$existingcm = $DB->get_record_sql(
    "SELECT l.* FROM {lti} l WHERE l.course = ? AND l.name = ?",
    [$course->id, 'ChemFlux-X activity']
);
if (!$existingcm) {
    $module = $DB->get_record('modules', ['name' => 'lti']);
    $moduleinfo = (object) [
        'modulename' => 'lti',
        'module' => $module->id,
        'course' => $course->id,
        'section' => 1,
        'visible' => 1,
        'name' => 'ChemFlux-X activity',
        'intro' => '',
        'introformat' => FORMAT_HTML,
        'typeid' => $typeid,
        'toolurl' => '',
        'launchcontainer' => LTI_LAUNCH_CONTAINER_EMBED_NO_BLOCKS,
        'instructorchoicesendname' => LTI_SETTING_ALWAYS,
        'instructorchoicesendemailaddr' => LTI_SETTING_ALWAYS,
        'instructorchoiceacceptgrades' => LTI_SETTING_NEVER,
        'grade' => 0,
    ];
    $moduleinfo = add_moduleinfo($moduleinfo, $course);
    $cmid = $moduleinfo->coursemodule;
    cli_writeln("Created activity cmid {$cmid}");
} else {
    // The tool type above was deleted and recreated, so it has a new id. An activity left
    // pointing at the old one launches into nothing, with no error until Moodle's auth
    // endpoint refuses the client id.
    if ((int) $existingcm->typeid !== (int) $typeid) {
        $DB->set_field('lti', 'typeid', $typeid, ['id' => $existingcm->id]);
        cli_writeln("Repointed the existing activity at tool type {$typeid}");
    }
    $cm = get_coursemodule_from_instance('lti', $existingcm->id, $course->id, false, MUST_EXIST);
    $cmid = $cm->id;
    cli_writeln("Activity already exists (cmid {$cmid})");
}

// ---------------------------------------------------------------- what the tool needs

cli_writeln("");
cli_writeln("=== register this in ChemFlux-X ===");
cli_writeln("activity cmid: {$cmid}   (pass to drive_launch.py --cmid)");
cli_writeln("issuer:        {$CFG->wwwroot}");
cli_writeln("client_id:     {$clientid}");
cli_writeln("deployment_id: {$typeid}");
cli_writeln("");
cli_writeln("uv run python -m app.register_platform \\");
cli_writeln("    --issuer {$CFG->wwwroot} \\");
cli_writeln("    --client-id {$clientid} \\");
cli_writeln("    --deployment-id {$typeid}");
