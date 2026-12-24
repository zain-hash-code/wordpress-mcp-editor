<?php
/** Remove everything demo/seed.php and the demo run created: `wp eval-file demo/reset.php`. Test sites only. */
foreach ( get_posts( array( 'post_type' => array( 'page', 'wp_template_part', 'wp_template' ), 'post_status' => 'any', 'numberposts' => -1 ) ) as $p ) {
	if ( preg_match( '/^(home|services|header|footer|accueil|elementor-page|nos-services)(-fr)?$/', $p->post_name ) ) {
		wp_delete_post( $p->ID, true );
	}
}
WP_CLI::success( 'Demo content removed.' );
