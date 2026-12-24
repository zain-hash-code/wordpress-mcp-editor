<?php
/**
 * Plugin Name: MCP Site Editor
 * Description: REST endpoints that let an MCP server edit Elementor pages safely: optimistic locking, snapshots, per-language clones, SEO meta and footer/header translations.
 * Version: 1.0.0
 * Requires at least: 6.6
 * Requires PHP: 7.4
 * License: MIT
 */

defined( 'ABSPATH' ) || exit;

final class MCP_Site_Editor {
	const NS            = 'mcp-editor/v1';
	const META_LANG     = '_mcpse_lang';
	const META_SOURCE   = '_mcpse_source';
	const META_SNAPSHOT = '_mcpse_snapshot';
	const META_SEO      = '_mcpse_seo';
	const MAX_SNAPSHOTS = 10;

	/** SEO fields and where each plugin keeps them. */
	const SEO_KEYS = array(
		'yoast'    => array(
			'title'          => '_yoast_wpseo_title',
			'description'    => '_yoast_wpseo_metadesc',
			'focus_keyword'  => '_yoast_wpseo_focuskw',
			'og_title'       => '_yoast_wpseo_opengraph-title',
			'og_description' => '_yoast_wpseo_opengraph-description',
		),
		'rankmath' => array(
			'title'          => 'rank_math_title',
			'description'    => 'rank_math_description',
			'focus_keyword'  => 'rank_math_focus_keyword',
			'og_title'       => 'rank_math_facebook_title',
			'og_description' => 'rank_math_facebook_description',
		),
	);

	public static function init() {
		add_action( 'rest_api_init', array( __CLASS__, 'routes' ) );
		add_filter( 'language_attributes', array( __CLASS__, 'language_attributes' ) );
		add_filter( 'wpseo_locale', array( __CLASS__, 'og_locale' ) );
		add_action( 'wp_head', array( __CLASS__, 'head' ), 2 );
		add_filter( 'pre_get_document_title', array( __CLASS__, 'fallback_title' ), 20 );
		add_filter( 'render_block_data', array( __CLASS__, 'swap_template_part' ) );
		add_filter( 'elementor/theme/get_location_templates/template_id', array( __CLASS__, 'swap_elementor_template' ) );
	}

	/* ------------------------------------------------------------- routes */

	public static function routes() {
		$id   = '(?P<id>\d+)';
		$edit = function ( WP_REST_Request $r ) {
			return current_user_can( 'edit_post', (int) $r['id'] );
		};
		$pages = function () {
			return current_user_can( 'edit_pages' );
		};
		$theme = function () {
			return current_user_can( 'edit_theme_options' );
		};
		$routes = array(
			array( '/site', 'GET', 'site', $pages ),
			array( '/documents', 'GET', 'list_documents', $pages ),
			array( "/documents/$id", 'GET', 'get_document', $edit ),
			array( "/documents/$id", 'PUT', 'put_document', $edit ),
			array( "/documents/$id/translation", 'POST', 'create_translation', $edit ),
			array( "/documents/$id/status", 'POST', 'set_status', $edit ),
			array( "/documents/$id/snapshots", 'GET', 'list_snapshots', $edit ),
			array( "/documents/$id/restore", 'POST', 'restore_snapshot', $edit ),
			array( '/template-parts', 'GET', 'list_parts', $theme ),
			array( '/template-parts/(?P<slug>[a-z0-9-]+)/translation', 'POST', 'translate_part', $theme ),
		);
		foreach ( $routes as $route ) {
			register_rest_route(
				self::NS,
				$route[0],
				array(
					'methods'             => $route[1],
					'callback'            => array( __CLASS__, $route[2] ),
					'permission_callback' => $route[3],
				)
			);
		}
	}

	private static function error( $code, $message, $status ) {
		return new WP_Error( $code, $message, array( 'status' => $status ) );
	}

	public static function site() {
		return array(
			'name'      => get_bloginfo( 'name' ),
			'url'       => home_url( '/' ),
			'language'  => get_bloginfo( 'language' ),
			'wordpress' => get_bloginfo( 'version' ),
			'elementor' => defined( 'ELEMENTOR_VERSION' ) ? ELEMENTOR_VERSION : null,
			'elementor_pro' => defined( 'ELEMENTOR_PRO_VERSION' ) ? ELEMENTOR_PRO_VERSION : null,
			'seo'       => self::seo_plugin(),
			'theme'     => get_stylesheet(),
			'block_theme' => wp_is_block_theme(),
			'plugin'    => '1.0.0',
		);
	}

	public static function list_documents( WP_REST_Request $r ) {
		$types = array( 'page', 'post', 'elementor_library' );
		$type  = $r['type'] ? $r['type'] : 'page';
		if ( ! in_array( $type, $types, true ) ) {
			return self::error( 'bad_type', 'type must be one of: ' . implode( ', ', $types ), 400 );
		}
		$query = new WP_Query(
			array(
				'post_type'      => $type,
				'post_status'    => array( 'publish', 'draft', 'pending', 'private', 'future' ),
				's'              => (string) $r['search'],
				'posts_per_page' => 100,
				'orderby'        => 'ID',
				'order'          => 'ASC',
			)
		);
		$out = array();
		foreach ( $query->posts as $post ) {
			if ( current_user_can( 'edit_post', $post->ID ) ) {
				$out[] = self::summary( $post );
			}
		}
		return array( 'documents' => $out, 'total' => (int) $query->found_posts );
	}

	private static function summary( WP_Post $post ) {
		return array(
			'id'          => $post->ID,
			'title'       => $post->post_title,
			'slug'        => $post->post_name,
			'type'        => $post->post_type,
			'status'      => $post->post_status,
			'url'         => get_permalink( $post ),
			'builder'     => self::elements( $post->ID ) ? 'elementor' : 'editor',
			'lang'        => self::lang( $post->ID ),
			'translation_of' => (int) get_post_meta( $post->ID, self::META_SOURCE, true ),
			'library_type' => get_post_meta( $post->ID, '_elementor_template_type', true ),
		);
	}

	private static function lang( $id ) {
		$lang = get_post_meta( $id, self::META_LANG, true );
		return $lang ? $lang : get_bloginfo( 'language' );
	}

	private static function elements( $id ) {
		$raw  = get_post_meta( $id, '_elementor_data', true );
		$data = is_array( $raw ) ? $raw : json_decode( (string) $raw, true );
		return is_array( $data ) ? $data : array();
	}

	/** Changes whenever anything this plugin can edit changes. */
	private static function hash( WP_Post $post ) {
		return substr( hash( 'sha256', wp_json_encode( array( $post->post_title, $post->post_content, self::elements( $post->ID ), self::get_seo( $post->ID ) ) ) ), 0, 16 );
	}

	public static function get_document( WP_REST_Request $r ) {
		$post = get_post( (int) $r['id'] );
		if ( ! $post ) {
			return self::error( 'not_found', 'No such page', 404 );
		}
		$elements = self::elements( $post->ID );
		return self::summary( $post ) + array(
			'hash'     => self::hash( $post ),
			'elements' => $elements,
			'content'  => $elements ? '' : $post->post_content,
			'seo'      => self::get_seo( $post->ID ),
			'schema'   => self::schema( $elements ),
		);
	}

	/* ------------------------------------------------------------- schema */

	/**
	 * Ask Elementor which settings of each widget hold text, images or links, so third-party
	 * widgets work too and CSS classes, ids and shortcodes are never offered for translation.
	 */
	private static function schema( array $elements ) {
		$types = array();
		$walk  = function ( $items ) use ( &$walk, &$types ) {
			foreach ( $items as $el ) {
				if ( 'widget' === ( $el['elType'] ?? '' ) ) {
					$types[ $el['widgetType'] ] = true;
				}
				$walk( $el['elements'] ?? array() );
			}
		};
		$walk( $elements );
		$out = array();
		if ( ! class_exists( '\Elementor\Plugin' ) ) {
			return $out;
		}
		foreach ( array_keys( $types ) as $type ) {
			$widget = \Elementor\Plugin::$instance->widgets_manager->get_widget_types( $type );
			if ( ! $widget || method_exists( $widget, 'get_atomic_controls' ) ) {
				$out[ $type ] = array( 'supported' => false );
				continue;
			}
			$out[ $type ] = array( 'supported' => true ) + self::classify( $widget->get_controls() );
		}
		return $out;
	}

	private static function classify( array $controls ) {
		$map  = array( 'text' => 'text', 'textarea' => 'text', 'wysiwyg' => 'html', 'media' => 'image', 'gallery' => 'gallery', 'url' => 'url' );
		$skip = '/(^_)|(_id$)|(_url$)|(css)|(class)|(anchor)|(shortcode)|(custom_attributes)|(^html$)|(^view$)/';
		$out  = array( 'fields' => array(), 'defaults' => array(), 'repeaters' => array() );
		foreach ( $controls as $name => $control ) {
			$type = $control['type'] ?? '';
			if ( 'content' !== ( $control['tab'] ?? 'content' ) || preg_match( $skip, $name ) ) {
				continue;
			}
			if ( 'repeater' === $type ) {
				$sub = self::classify( $control['fields'] ?? array() );
				if ( $sub['fields'] ) {
					$out['repeaters'][ $name ] = $sub['fields'];
				}
			} elseif ( isset( $map[ $type ] ) ) {
				$out['fields'][ $name ] = $map[ $type ];
				if ( 'text' === $map[ $type ] && ! empty( $control['default'] ) && is_string( $control['default'] ) ) {
					$out['defaults'][ $name ] = $control['default'];
				}
			}
		}
		$out['fields']    = (object) $out['fields'];
		$out['defaults']  = (object) $out['defaults'];
		$out['repeaters'] = is_array( $out['repeaters'] ) ? (object) $out['repeaters'] : $out['repeaters'];
		return $out;
	}

	/* -------------------------------------------------------------- write */

	public static function put_document( WP_REST_Request $r ) {
		$post = get_post( (int) $r['id'] );
		if ( ! $post ) {
			return self::error( 'not_found', 'No such page', 404 );
		}
		$body = $r->get_json_params();
		$lock = self::lock( $post->ID );
		if ( is_wp_error( $lock ) ) {
			return $lock;
		}
		try {
			if ( empty( $body['expected_hash'] ) || self::hash( $post ) !== $body['expected_hash'] ) {
				return self::error( 'changed', 'The page changed since it was read. Read it again and retry.', 409 );
			}
			$snapshot = self::snapshot( $post, sanitize_text_field( $body['reason'] ?? 'edit' ) );
			$saved    = self::write( $post->ID, $body );
			if ( is_wp_error( $saved ) ) {
				return $saved;
			}
		} finally {
			self::unlock( $post->ID );
		}
		$post = get_post( $post->ID );
		return self::summary( $post ) + array( 'hash' => self::hash( $post ), 'snapshot' => $snapshot );
	}

	/** add_option is an atomic INSERT, so two editors cannot both pass the hash check. */
	private static function lock( $id ) {
		$name = "mcpse_lock_$id";
		$held = (int) get_option( $name );
		if ( $held && $held < time() - 30 ) {
			delete_option( $name );
		}
		return add_option( $name, time(), '', false ) ? true : self::error( 'locked', 'Another edit to this page is in progress. Retry in a moment.', 409 );
	}

	private static function unlock( $id ) {
		delete_option( "mcpse_lock_$id" );
	}

	private static function write( $id, array $body ) {
		$update = array( 'ID' => $id );
		if ( isset( $body['title'] ) ) {
			$update['post_title'] = sanitize_text_field( $body['title'] );
		}
		if ( isset( $body['content'] ) && ! isset( $body['elements'] ) ) {
			$update['post_content'] = $body['content']; // wp_update_post applies kses for users without unfiltered_html.
		}
		if ( count( $update ) > 1 ) {
			$done = wp_update_post( wp_slash( $update ), true );
			if ( is_wp_error( $done ) ) {
				return $done;
			}
		}
		if ( isset( $body['elements'] ) ) {
			if ( ! class_exists( '\Elementor\Plugin' ) ) {
				return self::error( 'no_elementor', 'Elementor is not active', 409 );
			}
			// Document::save sanitises, stores and queues the CSS and content rebuild, like the editor does.
			$document = \Elementor\Plugin::$instance->documents->get( $id, false );
			if ( ! $document || ! $document->save( array( 'elements' => $body['elements'] ) ) ) {
				return self::error( 'save_failed', 'Elementor refused to save the page', 500 );
			}
			\Elementor\Core\Files\CSS\Post::create( $id )->update();
		}
		if ( ! empty( $body['seo'] ) && is_array( $body['seo'] ) ) {
			self::set_seo( $id, $body['seo'] );
			wp_update_post( array( 'ID' => $id ) ); // lets SEO plugins refresh their index
		}
		clean_post_cache( $id );
		return true;
	}

	/* ---------------------------------------------------------- snapshots */

	private static function snapshot( WP_Post $post, $reason ) {
		$snap = array(
			'id'       => wp_generate_uuid4(),
			'at'       => gmdate( 'c' ),
			'by'       => wp_get_current_user()->user_login,
			'reason'   => $reason,
			'title'    => $post->post_title,
			'content'  => $post->post_content,
			'elements' => self::elements( $post->ID ),
			'seo'      => self::get_seo( $post->ID ),
		);
		add_post_meta( $post->ID, self::META_SNAPSHOT, wp_slash( wp_json_encode( $snap ) ) );
		$all = get_post_meta( $post->ID, self::META_SNAPSHOT );
		foreach ( array_slice( $all, 0, max( 0, count( $all ) - self::MAX_SNAPSHOTS ) ) as $old ) {
			delete_post_meta( $post->ID, self::META_SNAPSHOT, wp_slash( $old ) );
		}
		return $snap['id'];
	}

	private static function snapshots( $id ) {
		return array_reverse(
			array_map(
				function ( $raw ) {
					return json_decode( $raw, true );
				},
				get_post_meta( $id, self::META_SNAPSHOT )
			)
		);
	}

	public static function list_snapshots( WP_REST_Request $r ) {
		return array(
			'snapshots' => array_map(
				function ( $s ) {
					return array_intersect_key( $s, array_flip( array( 'id', 'at', 'by', 'reason', 'title' ) ) );
				},
				self::snapshots( (int) $r['id'] )
			),
		);
	}

	public static function restore_snapshot( WP_REST_Request $r ) {
		$post = get_post( (int) $r['id'] );
		foreach ( self::snapshots( $post->ID ) as $snap ) {
			if ( $snap['id'] === $r['snapshot'] ) {
				$undo = self::snapshot( $post, 'before restore' );
				$body = array( 'title' => $snap['title'], 'seo' => $snap['seo'] );
				if ( $snap['elements'] ) {
					$body['elements'] = $snap['elements'];
				} else {
					$body['content'] = $snap['content'];
				}
				$saved = self::write( $post->ID, $body );
				if ( is_wp_error( $saved ) ) {
					return $saved;
				}
				$post = get_post( $post->ID );
				return self::summary( $post ) + array( 'hash' => self::hash( $post ), 'snapshot' => $undo );
			}
		}
		return self::error( 'no_snapshot', 'No such snapshot on this page', 404 );
	}

	/* -------------------------------------------------------- translation */

	public static function create_translation( WP_REST_Request $r ) {
		$source = get_post( (int) $r['id'] );
		$body   = $r->get_json_params();
		$lang   = $body['lang'] ?? '';
		if ( ! $source || ! preg_match( '/^[a-z]{2,3}(-[A-Z]{2})?$/', $lang ) ) {
			return self::error( 'bad_request', 'lang must look like "fr" or "fr-CA"', 400 );
		}
		if ( ! current_user_can( get_post_type_object( $source->post_type )->cap->create_posts ) ) {
			return self::error( 'forbidden', 'This user cannot create pages', 403 );
		}
		if ( ( $body['expected_hash'] ?? '' ) !== self::hash( $source ) ) {
			return self::error( 'changed', 'The source page changed since it was read. Read it again and retry.', 409 );
		}
		if ( self::find_translation( $source->ID, $lang ) ) {
			return self::error( 'exists', 'A translation already exists: page ' . self::find_translation( $source->ID, $lang ), 409 );
		}
		$parent = $source->post_parent ? self::find_translation( $source->post_parent, $lang ) : 0;
		$new_id = wp_insert_post(
			wp_slash(
				array(
					'post_type'      => $source->post_type,
					'post_status'    => 'draft',
					'post_title'     => sanitize_text_field( $body['title'] ?? $source->post_title ),
					'post_name'      => sanitize_title( ! empty( $body['slug'] ) ? $body['slug'] : $source->post_name . '-' . strtolower( $lang ) ),
					'post_content'   => $source->post_content,
					'post_excerpt'   => $source->post_excerpt,
					'post_parent'    => $parent ? $parent : $source->post_parent,
					'menu_order'     => $source->menu_order,
					'comment_status' => $source->comment_status,
				)
			),
			true
		);
		if ( is_wp_error( $new_id ) ) {
			return $new_id;
		}
		// Copy design meta (template, page settings, featured image, theme options), not caches or our own data.
		$skip = '/^(_edit_|_wp_old_|_mcpse_|_yoast_|rank_math_|_elementor_css|_elementor_element_cache|_elementor_page_assets|_elementor_data$)/';
		foreach ( get_post_meta( $source->ID ) as $key => $values ) {
			if ( ! preg_match( $skip, $key ) ) {
				foreach ( $values as $value ) {
					add_post_meta( $new_id, $key, wp_slash( maybe_unserialize( $value ) ) );
				}
			}
		}
		update_post_meta( $new_id, self::META_LANG, $lang );
		update_post_meta( $new_id, self::META_SOURCE, $source->ID );
		$saved = self::write( $new_id, array_intersect_key( $body, array_flip( array( 'elements', 'content', 'seo' ) ) ) );
		if ( is_wp_error( $saved ) ) {
			wp_delete_post( $new_id, true );
			return $saved;
		}
		$post = get_post( $new_id );
		return self::summary( $post ) + array( 'hash' => self::hash( $post ) );
	}

	private static function find_translation( $source_id, $lang ) {
		$ids = get_posts(
			array(
				'post_type'   => 'any',
				'post_status' => array( 'publish', 'draft', 'pending', 'private', 'future' ),
				'fields'      => 'ids',
				'numberposts' => 1,
				'meta_query'  => array(
					array( 'key' => self::META_SOURCE, 'value' => $source_id ),
					array( 'key' => self::META_LANG, 'value' => $lang ),
				),
			)
		);
		return $ids ? $ids[0] : 0;
	}

	public static function set_status( WP_REST_Request $r ) {
		$status = $r['status'];
		$post   = get_post( (int) $r['id'] );
		if ( ! in_array( $status, array( 'publish', 'draft' ), true ) ) {
			return self::error( 'bad_status', 'status must be publish or draft', 400 );
		}
		if ( 'publish' === $status && ! current_user_can( get_post_type_object( $post->post_type )->cap->publish_posts ) ) {
			return self::error( 'forbidden', 'This user cannot publish', 403 );
		}
		$done = wp_update_post( array( 'ID' => $post->ID, 'post_status' => $status ), true );
		return is_wp_error( $done ) ? $done : self::summary( get_post( $post->ID ) );
	}

	/* ------------------------------------------------ header / footer parts */

	public static function list_parts() {
		$out = array();
		if ( wp_is_block_theme() ) {
			foreach ( get_block_templates( array(), 'wp_template_part' ) as $part ) {
				if ( in_array( $part->area, array( 'header', 'footer' ), true ) ) {
					$out[] = array(
						'slug'    => $part->slug,
						'area'    => $part->area,
						'title'   => $part->title,
						'content' => self::expand( $part->content ),
					);
				}
			}
		}
		return array( 'block_theme' => wp_is_block_theme(), 'parts' => $out );
	}

	/** Inline patterns and saved menus, so the text inside them can be translated as well. */
	private static function expand( $content ) {
		$walk = function ( array $blocks ) use ( &$walk ) {
			foreach ( $blocks as &$block ) {
				if ( 'core/navigation' === $block['blockName'] && ! empty( $block['attrs']['ref'] ) ) {
					$menu = get_post( (int) $block['attrs']['ref'] );
					unset( $block['attrs']['ref'] );
					$block['innerBlocks']  = $menu ? $walk( parse_blocks( $menu->post_content ) ) : array();
					$block['innerContent'] = array_fill( 0, count( $block['innerBlocks'] ), null );
				} else {
					$block['innerBlocks'] = $walk( $block['innerBlocks'] );
				}
			}
			return $blocks;
		};
		return serialize_blocks( $walk( resolve_pattern_blocks( parse_blocks( $content ) ) ) );
	}

	public static function translate_part( WP_REST_Request $r ) {
		$lang = (string) $r['lang'];
		$part = get_block_template( get_stylesheet() . '//' . $r['slug'], 'wp_template_part' );
		if ( ! $part || ! preg_match( '/^[a-z]{2,3}(-[A-Z]{2})?$/', $lang ) || ! is_string( $r['content'] ) ) {
			return self::error( 'bad_request', 'Unknown template part, or bad lang/content', 400 );
		}
		$slug     = $r['slug'] . '-' . strtolower( $lang );
		$existing = get_block_template( get_stylesheet() . '//' . $slug, 'wp_template_part' );
		$id       = wp_insert_post(
			wp_slash(
				array(
					'ID'           => $existing && $existing->wp_id ? $existing->wp_id : 0,
					'post_type'    => 'wp_template_part',
					'post_status'  => 'publish',
					'post_name'    => $slug,
					'post_title'   => $part->title . " ($lang)",
					'post_content' => $r['content'],
					'tax_input'    => array(
						'wp_theme'              => array( get_stylesheet() ),
						'wp_template_part_area' => array( $part->area ),
					),
				)
			),
			true
		);
		if ( is_wp_error( $id ) ) {
			return $id;
		}
		return array( 'id' => $id, 'slug' => $slug, 'area' => $part->area, 'updated' => (bool) $existing );
	}

	/* ---------------------------------------------------------------- SEO */

	private static function seo_plugin() {
		if ( defined( 'WPSEO_VERSION' ) ) {
			return 'yoast';
		}
		return class_exists( 'RankMath' ) ? 'rankmath' : 'builtin';
	}

	private static function get_seo( $id ) {
		$plugin = self::seo_plugin();
		$out    = array();
		if ( 'builtin' === $plugin ) {
			$saved = get_post_meta( $id, self::META_SEO, true );
			foreach ( array_keys( self::SEO_KEYS['yoast'] ) as $field ) {
				$out[ $field ] = is_array( $saved ) ? ( $saved[ $field ] ?? '' ) : '';
			}
			return $out;
		}
		foreach ( self::SEO_KEYS[ $plugin ] as $field => $key ) {
			$out[ $field ] = (string) get_post_meta( $id, $key, true );
		}
		return $out;
	}

	private static function set_seo( $id, array $seo ) {
		$plugin = self::seo_plugin();
		$seo    = array_map( 'sanitize_text_field', array_intersect_key( $seo, self::SEO_KEYS['yoast'] ) );
		if ( 'builtin' === $plugin ) {
			update_post_meta( $id, self::META_SEO, wp_slash( $seo + self::get_seo( $id ) ) );
			return;
		}
		foreach ( $seo as $field => $value ) {
			update_post_meta( $id, self::SEO_KEYS[ $plugin ][ $field ], wp_slash( $value ) );
		}
	}

	/* ----------------------------------------------------------- frontend */

	private static function current_lang() {
		return is_singular() ? get_post_meta( get_queried_object_id(), self::META_LANG, true ) : '';
	}

	public static function language_attributes( $output ) {
		$lang = self::current_lang();
		return $lang ? preg_replace( '/lang="[^"]*"/', 'lang="' . esc_attr( $lang ) . '"', $output ) : $output;
	}

	public static function og_locale( $locale ) {
		$lang = self::current_lang();
		if ( ! $lang ) {
			return $locale;
		}
		$default = array( 'fr' => 'fr_FR', 'de' => 'de_DE', 'es' => 'es_ES', 'it' => 'it_IT', 'pt' => 'pt_PT', 'nl' => 'nl_NL', 'bg' => 'bg_BG', 'ar' => 'ar_AR' );
		return $default[ $lang ] ?? str_replace( '-', '_', $lang );
	}

	public static function head() {
		if ( ! is_singular() ) {
			return;
		}
		$id     = get_queried_object_id();
		$source = (int) get_post_meta( $id, self::META_SOURCE, true );
		$source = $source ? $source : $id;
		$others = get_posts(
			array(
				'post_type'   => 'any',
				'numberposts' => 50,
				'post_status' => 'publish',
				'meta_key'    => self::META_SOURCE, // phpcs:ignore WordPress.DB.SlowDBQuery
				'meta_value'  => $source, // phpcs:ignore WordPress.DB.SlowDBQuery
			)
		);
		if ( $others && 'publish' === get_post_status( $source ) ) {
			printf( '<link rel="alternate" hreflang="x-default" href="%s" />' . "\n", esc_url( get_permalink( $source ) ) );
			foreach ( array_merge( array( get_post( $source ) ), $others ) as $post ) {
				printf( '<link rel="alternate" hreflang="%s" href="%s" />' . "\n", esc_attr( self::lang( $post->ID ) ), esc_url( get_permalink( $post ) ) );
			}
		}
		if ( 'builtin' === self::seo_plugin() ) {
			$seo = self::get_seo( $id );
			if ( $seo['description'] ) {
				printf( '<meta name="description" content="%s" />' . "\n", esc_attr( $seo['description'] ) );
			}
		}
	}

	public static function fallback_title( $title ) {
		if ( 'builtin' === self::seo_plugin() && is_singular() ) {
			$seo = self::get_seo( get_queried_object_id() );
			return $seo['title'] ? $seo['title'] : $title;
		}
		return $title;
	}

	/** On a French page, render footer-fr instead of footer when it exists. */
	public static function swap_template_part( $block ) {
		if ( 'core/template-part' !== ( $block['blockName'] ?? '' ) || empty( $block['attrs']['slug'] ) ) {
			return $block;
		}
		$lang = self::current_lang();
		if ( $lang ) {
			$theme = $block['attrs']['theme'] ?? get_stylesheet();
			$slug  = $block['attrs']['slug'] . '-' . strtolower( $lang );
			if ( get_block_template( $theme . '//' . $slug, 'wp_template_part' ) ) {
				$block['attrs']['slug'] = $slug;
			}
		}
		return $block;
	}

	/** The same for Elementor Pro Theme Builder headers and footers. */
	public static function swap_elementor_template( $template_id ) {
		$lang       = self::current_lang();
		$translated = $lang ? self::find_translation( $template_id, $lang ) : 0;
		return $translated && 'publish' === get_post_status( $translated ) ? $translated : $template_id;
	}
}

MCP_Site_Editor::init();
