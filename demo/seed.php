<?php
/**
 * Demo content: `wp eval-file demo/seed.php`. Creates a small clinic site made with stock Elementor widgets.
 * For a throwaway test site only. Refuses to run when the demo pages already exist.
 */
if ( get_page_by_path( 'services' ) ) {
	WP_CLI::error( 'Demo pages already exist.' );
}
require_once ABSPATH . 'wp-admin/includes/image.php';
require_once ABSPATH . 'wp-admin/includes/file.php';
require_once ABSPATH . 'wp-admin/includes/media.php';

$tmp = wp_tempnam( 'clinic-room.jpg' );
copy( __DIR__ . '/media/clinic-room.jpg', $tmp );
$image_id = media_handle_sideload( array( 'name' => 'clinic-room.jpg', 'tmp_name' => $tmp ), 0 );
$image    = array( 'id' => $image_id, 'url' => wp_get_attachment_url( $image_id ), 'alt' => 'Treatment room with a window', 'source' => 'library' );

$n  = 0;
$id = function () use ( &$n ) {
	return substr( md5( 'demo' . ( ++$n ) ), 0, 7 );
};
$w  = function ( $type, $settings ) use ( $id ) {
	return array( 'id' => $id(), 'elType' => 'widget', 'widgetType' => $type, 'settings' => $settings, 'elements' => array() );
};
$c  = function ( $settings, $children, $inner = false ) use ( $id ) {
	return array( 'id' => $id(), 'elType' => 'container', 'settings' => $settings, 'elements' => $children, 'isInner' => $inner );
};
$px   = function ( $v ) { return array( 'unit' => 'px', 'top' => "$v", 'right' => '24', 'bottom' => "$v", 'left' => '24', 'isLinked' => false ); };
$size = function ( $v, $u = 'px' ) { return array( 'unit' => $u, 'size' => $v ); };
$font = function ( $prefix, $v, $weight ) use ( $size ) {
	return array( $prefix . '_typography' => 'custom', $prefix . '_font_family' => 'Georgia', $prefix . '_font_size' => $size( $v ), $prefix . '_font_weight' => $weight, $prefix . '_line_height' => $size( 1.15, 'em' ) );
};
$link   = function ( $url ) { return array( 'url' => $url, 'is_external' => '', 'nofollow' => '' ); };
$button = function ( $text, $url ) use ( $w, $link ) {
	return $w( 'button', array( 'text' => $text, 'link' => $link( $url ), 'background_background' => 'classic', 'background_color' => '#1F5458', 'border_radius' => array( 'unit' => 'px', 'top' => '6', 'right' => '6', 'bottom' => '6', 'left' => '6', 'isLinked' => true ), '_css_classes' => 'cta-main' ) );
};
$box = function ( $icon, $title, $text ) use ( $w, $c, $size ) {
	return $c( array( 'content_width' => 'full', 'width' => array( 'unit' => '%', 'size' => 32 ), 'background_background' => 'classic', 'background_color' => '#FFFFFF' ), array( $w( 'icon-box', array( 'selected_icon' => array( 'value' => "fas fa-$icon", 'library' => 'fa-solid' ), 'title_text' => $title, 'description_text' => $text, 'primary_color' => '#B4553B', 'title_color' => '#173F42', 'title_typography_typography' => 'custom', 'title_typography_font_size' => $size( 22 ), 'icon_size' => $size( 34 ), 'text_align' => 'start', '_padding' => array( 'unit' => 'px', 'top' => '14', 'right' => '14', 'bottom' => '14', 'left' => '14', 'isLinked' => true ) ) ) ), true );
};

$home = array(
	$c( array( 'flex_direction' => 'row', 'flex_align_items' => 'center', 'padding' => $px( 72 ), 'background_background' => 'classic', 'background_color' => '#E9F0EF' ), array(
		$c( array( 'content_width' => 'full', 'width' => array( 'unit' => '%', 'size' => 52 ) ), array(
			$w( 'heading', array( 'title' => 'Gentle dental care, five minutes from the harbor', 'header_size' => 'h1', 'title_color' => '#173F42' ) + $font( 'typography', 52, '500' ) ),
			$w( 'text-editor', array( 'editor' => '<p>We see new patients within <strong>two working days</strong>. Read about <a href="' . home_url( '/services/' ) . '">our services</a> or call us before 10 am for a same-day visit.</p>' ) ),
			$button( 'Book a visit', home_url( '/services/#book' ) ),
		), true ),
		$c( array( 'content_width' => 'full', 'width' => array( 'unit' => '%', 'size' => 44 ) ), array(
			$w( 'image', array( 'image' => $image, 'image_size' => 'large', 'image_border_radius' => array( 'unit' => 'px', 'top' => '14', 'right' => '14', 'bottom' => '14', 'left' => '14', 'isLinked' => true ) ) ),
		), true ),
	) ),
	$c( array( 'flex_direction' => 'row', 'padding' => $px( 56 ), 'background_background' => 'classic', 'background_color' => '#F7F3EE' ), array(
		$box( 'tooth', 'Check-ups', 'A full exam, cleaning and a plain-language plan in 40 minutes.' ),
		$box( 'child', 'Children', 'Short, calm appointments and a dentist who explains every step.' ),
		$box( 'clock', 'Emergencies', 'Pain or a broken tooth? We keep two slots free every day.' ),
	) ),
	$c( array( 'flex_direction' => 'column', 'padding' => $px( 64 ) ), array(
		$w( 'heading', array( 'title' => 'Before your first visit', 'title_color' => '#173F42' ) + $font( 'typography', 36, '500' ) ),
		$w( 'icon-list', array( 'icon_list' => array(
			array( '_id' => 'a11ce01', 'text' => 'Bring your insurance card', 'selected_icon' => array( 'value' => 'fas fa-check', 'library' => 'fa-solid' ) ),
			array( '_id' => 'a11ce02', 'text' => 'List the medicines you take', 'selected_icon' => array( 'value' => 'fas fa-check', 'library' => 'fa-solid' ) ),
			array( '_id' => 'a11ce03', 'text' => 'Arrive ten minutes early', 'selected_icon' => array( 'value' => 'fas fa-check', 'library' => 'fa-solid' ) ),
		), 'icon_color' => '#B4553B' ) ),
	) ),
);
$services = array(
	$c( array( 'flex_direction' => 'column', 'padding' => $px( 72 ), 'background_background' => 'classic', 'background_color' => '#E9F0EF' ), array(
		$w( 'heading', array( 'title' => 'Our services', 'header_size' => 'h1', 'title_color' => '#173F42' ) + $font( 'typography', 48, '500' ) ),
		$w( 'text-editor', array( 'editor' => '<p>Every price is agreed before treatment starts.</p><ul><li>Check-up and cleaning</li><li>Fillings and crowns</li><li>Teeth whitening</li></ul>' ) ),
		$button( 'Back to the home page', home_url( '/home/' ) ),
	) ),
);

// A full-width block template: header, page content, footer.
wp_insert_post( wp_slash( array( 'post_type' => 'wp_template', 'post_status' => 'publish', 'post_name' => 'elementor-page', 'post_title' => 'Elementor page', 'post_content' => '<!-- wp:template-part {"slug":"header","tagName":"header"} /--><!-- wp:post-content {"layout":{"type":"default"}} /--><!-- wp:template-part {"slug":"footer","tagName":"footer"} /-->', 'tax_input' => array( 'wp_theme' => array( get_stylesheet() ) ) ) ) );

$pages = array(
	'home'     => array( 'Home', $home, 'Dentist near the harbor | Harbor Dental', 'Friendly dental clinic by the harbor. New patients seen within two working days.' ),
	'services' => array( 'Services', $services, 'Dental services and prices | Harbor Dental', 'Check-ups, fillings, crowns and whitening with prices agreed before we start.' ),
);
wp_set_current_user( 1 );
foreach ( $pages as $slug => $page ) {
	$pid = wp_insert_post( array( 'post_type' => 'page', 'post_status' => 'publish', 'post_title' => $page[0], 'post_name' => $slug ) );
	update_post_meta( $pid, '_elementor_edit_mode', 'builder' );
	update_post_meta( $pid, '_elementor_template_type', 'wp-page' );
	update_post_meta( $pid, '_wp_page_template', 'elementor-page' );
	\Elementor\Plugin::$instance->documents->get( $pid, false )->save( array( 'elements' => $page[1] ) );
	update_post_meta( $pid, '_yoast_wpseo_title', $page[2] );
	update_post_meta( $pid, '_yoast_wpseo_metadesc', $page[3] );
	wp_update_post( array( 'ID' => $pid ) );
	WP_CLI::log( "$slug: page $pid" );
}

$parts = array(
	'header' => '<!-- wp:group {"style":{"spacing":{"padding":{"top":"20px","bottom":"20px","left":"32px","right":"32px"}}},"layout":{"type":"flex","justifyContent":"space-between"}} --><div class="wp-block-group" style="padding-top:20px;padding-right:32px;padding-bottom:20px;padding-left:32px"><!-- wp:site-title {"level":0} /--><!-- wp:navigation {"overlayMenu":"never"} --><!-- wp:navigation-link {"label":"Home","url":"/home/"} /--><!-- wp:navigation-link {"label":"Services","url":"/services/"} /--><!-- /wp:navigation --></div><!-- /wp:group -->',
	'footer' => '<!-- wp:group {"style":{"color":{"background":"#173f42","text":"#ffffff"},"elements":{"link":{"color":{"text":"#ffffff"}}},"spacing":{"padding":{"top":"40px","bottom":"40px","left":"32px","right":"32px"}}},"layout":{"type":"constrained"}} --><div class="wp-block-group has-text-color has-background has-link-color" style="color:#ffffff;background-color:#173f42;padding-top:40px;padding-right:32px;padding-bottom:40px;padding-left:32px"><!-- wp:paragraph --><p><strong>Harbor Dental</strong> is open Monday to Friday, 8 am to 6 pm.</p><!-- /wp:paragraph --><!-- wp:paragraph --><p>12 Quay Street. <a href="/services/">See all services</a></p><!-- /wp:paragraph --></div><!-- /wp:group -->',
);
foreach ( $parts as $slug => $content ) {
	wp_insert_post( wp_slash( array( 'post_type' => 'wp_template_part', 'post_status' => 'publish', 'post_name' => $slug, 'post_title' => ucfirst( $slug ), 'post_content' => $content, 'tax_input' => array( 'wp_theme' => array( get_stylesheet() ), 'wp_template_part_area' => array( $slug ) ) ) ) );
}
WP_CLI::success( 'Demo site ready.' );
